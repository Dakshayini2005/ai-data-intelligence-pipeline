# AI Data Intelligence Pipeline — Architecture

## 1. System Overview & Data Flow

```
 Source Adapters                 Async Crawler Layer            Extraction
 (arXiv, RSS x9,          ---->  BoundedHttpClient        --->  HTML/Atom/JSON
  RemoteOK, ProductHunt,          - global semaphore             parsing ->
  YC/Playwright)                  - per-domain semaphore         ContentSections
                                  - 429/5xx backoff+jitter
       |                                                              |
       v                                                              v
 RawDocument  ------------------------------------------------->  LLM Orchestrator
 (source, url, html,                                               Gemini -> Groq -> DeepSeek
  visible_text, metadata)                                          - chunking (title/headings/
       |                                                              main/metadata/tables priority)
       |                                                            - 429: backoff+jitter, retry
       |                                                            - 413: shrink payload, retry
       |                                                            - invalid JSON: reject, retry
       v                                                            - provider down: fallback
 Freshness Gate (news/jobs only)                                     |
 resolve_publication_date() -> is_fresh()                            v
 unverifiable date = REJECTED, never assumed fresh              Validated Pydantic record
                                                                       |
                                                                       v
                                                                 Entity Resolver
                                                                 normalize -> alias -> exact
                                                                 -> fuzzy -> LLM-assisted
                                                                       |
                                                                       v
                                                                 Dedup key + Upsert
                                                                 (SQLite dev / Postgres prod)
                                                                       |
                                                                       v
                                                                 Google Sheets Export
                                                                 (6 tabs, batched writes)
```

Every stage is independently callable and independently testable
(`BaseSourceAdapter`, `LLMOrchestrator`, `EntityResolver`, repository
functions each have direct unit/integration tests — 50 passing).

## 2. Concurrency & 500k+ Scaling Strategy

The MVP runs single-process with `asyncio` + bounded semaphores. Scaling to
500,000+ records does **not** require a rewrite — it requires:

1. **Partition by source, not by record.** Each of the ~15 configured
   source adapters already runs as an independent async task
   (`pipeline/ingestion.py::ingest_all`). At scale, each adapter becomes a
   separate worker process/container consuming from a shared queue
   (Redis Streams or SQS) instead of an in-process `asyncio.gather`.
2. **Stateless workers.** `BoundedHttpClient`, `LLMOrchestrator`, and
   `EntityResolver` hold no per-run global state beyond their constructor
   config — any number of worker replicas can run the same code against a
   shared Postgres instance and a shared entity registry table.
3. **Queue between every stage.** `discover → fetch`, `fetch → extract`,
   `extract → resolve+store` each become queue-connected stages so a slow
   LLM stage doesn't block a fast crawl stage. Horizontal scaling = adding
   consumers to the relevant queue.
4. **Postgres over SQLite** for concurrent writers. `storage/repositories.py`
   already selects `sqlite_insert` vs `postgresql_insert` at runtime from the
   session's dialect and issues a real `ON CONFLICT (dedup_key) DO UPDATE` -
   no code change needed when switching `DATABASE_URL` to Postgres.
5. **Per-domain rate limiting stays in effect** regardless of worker count
   — a distributed per-domain token bucket (Redis-backed) replaces the
   in-process `asyncio.Semaphore` so 50 workers don't collectively hammer
   one domain.

## 3. 413 / 429 Handling

- **429 (rate limit)** — both the crawler (`crawlers/http_client.py`) and
  the LLM orchestrator (`llm/orchestrator.py`) implement exponential
  backoff with jitter (`base * 2^attempt + random jitter`, capped), honor
  a `Retry-After` header when present, and cap total attempts before
  giving up on that provider/domain.
- **413 (payload too large)** — LLM orchestrator only: on `PayloadTooLargeError`,
  the content budget is shrunk (`max_chars *= 0.6`) and the prioritized
  payload is rebuilt (title > headings > main content > metadata > tables >
  remaining text, via `llm/chunking.py`), then retried immediately (no
  backoff needed — it isn't a rate issue).

## 4. Freshness & Duplicate Prevention

- **Freshness**: `extraction/date_parser.py` tries JSON-LD → OpenGraph →
  relative text ("2 hours ago") → absolute text, in that priority order.
  An unresolvable date returns `None`, and `is_fresh(None, ...)` is
  **always False** — unverifiable content is rejected, never assumed
  fresh. This is enforced only for the News/Jobs sources (bulk sources
  like arXiv are evergreen catalogs, not "what's new today" feeds).
- **Duplicates**: every record type gets a deterministic `dedup_key`
  (`storage/dedup.py`) — arXiv ID or canonical URL hash for papers,
  canonical URL hash for jobs/news, normalized-name(+domain/company) for
  startups/products. A `UniqueConstraint` on `dedup_key` plus an
  upsert-on-conflict write path (`storage/repositories.py`) makes re-runs
  idempotent: a second pass updates metadata (e.g. a fresher GitHub star
  count) instead of inserting a duplicate row.

## 5. Storage Architecture

SQLAlchemy 2.0 async ORM, SQLite for zero-setup local dev
(`sqlite+aiosqlite`), Postgres for anything beyond that
(`postgresql+asyncpg`) via a single `DATABASE_URL` env var — no code
changes needed to switch. Tables: `startups`, `products`,
`research_papers`, `jobs`, `news` (each with `dedup_key` UNIQUE,
indexed `source_name`/`collected_at`/`content_hash`, plus a flexible
`payload` JSON column for fields that don't need their own indexed
column), `entities` + `entity_mappings` (resolution audit log),
`source_documents` (raw-fetch provenance), `crawl_runs` (per-run metrics).
No vector/graph store is used — nothing in this pipeline needs semantic
similarity search; entity matching is deterministic.

## 6. Relationships Between Entities

`products.canonical_startup_name` and `jobs.canonical_company` are foreign
keys (by canonical name, resolved through `EntityResolver`) into the
`entities` table — so "which products belong to OpenAI" or "which jobs are
at Anthropic" are answerable via a join on the canonical name rather than
fuzzy string matching at query time. Research papers link to GitHub repos
via `github_url`/`github_stars` (nullable — never fabricated if no repo is
discoverable).

## 7. Distributed Crawler Strategy

Source-adapter interface (`crawlers/base.py::BaseSourceAdapter`) decouples
the orchestrator from per-site logic entirely: `discover() -> fetch() ->
parse() -> validate()`. Adding source #16 is a new adapter class, not a
pipeline change. At scale, each adapter type is deployed as its own
worker pool sized to that source's realistic throughput (an RSS feed
adapter needs far fewer workers than a paginated bulk API). A single
adapter's crash is caught at the ingestion layer (`pipeline/ingestion.py`)
and logged — it never takes down the other ~14 sources in the same run.

## 8. Observability & Failure Handling

`observability/logging.py` provides structured JSON logging (structlog)
and a `RunMetrics` dataclass tracking, per source and in aggregate: pages
discovered/fetched, HTTP failures, retries, LLM calls/failures, records
extracted/rejected, duplicates, freshness failures, entity matches. Every
retry/backoff/fallback/rejection event is logged with source, URL, stage,
attempt number, and error type (see `llm/orchestrator.py` and
`crawlers/http_client.py` log calls) — this is what an on-call engineer
or evaluator would inspect first after a run.

## 9. Anti-Bot / Startup & Product Sourcing Strategy

Per the non-negotiable data-integrity rule, this project never fakes
successful access to a protected source. Two sources needed something
beyond a plain GET:

- **Y Combinator directory** — client-side rendered. Handled honestly via
  a Playwright headless-Chromium adapter that scrolls and reads the
  hydrated DOM (`crawlers/startups/yc_adapter.py`), isolated from the
  aiohttp-based crawler since it has its own concurrency model (one
  browser context per run, not per-request).
- **Product Hunt** — official GraphQL API, requires a developer token.
  The adapter is fully wired to the correct query/pagination shape and
  activates the moment `PRODUCTHUNT_TOKEN` is set — no login-wall
  scraping is attempted as a substitute.

For heavier future needs (Crunchbase/PitchBook-scale startup data), the
correct path is a paid API integration behind the same
`BaseSourceAdapter` interface, not scraping around anti-bot protection.
