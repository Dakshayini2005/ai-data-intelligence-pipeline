# AI Data Intelligence Pipeline

A scalable, fault-tolerant ingestion pipeline that collects AI startups, products,
research papers, fresh AI news, and AI job postings; extracts structured records
via a multi-tier LLM fallback chain; deterministically resolves entities; and
exports everything to Google Sheets — with full source provenance and zero
fabricated data.

## 1. Project Overview

The pipeline implements this data flow end to end:

```
SOURCE → FETCH → RAW CONTENT → EXTRACTION → VALIDATION → NORMALIZATION
       → ENTITY RESOLUTION → STRUCTURED RECORD → STORAGE → SHEETS EXPORT
```

Every record carries a `source` block (name, URL, collected_at, content hash,
LLM provider/model, extraction confidence). If a field can't be verified from
source content, it is `null` — never guessed. See [`docs/architecture.md`](docs/architecture.md)
for the full design write-up.

## 2. Architecture

See [`docs/architecture.md`](docs/architecture.md) (≤3 pages) for the diagram
and detailed design. In short:

```
Source adapters (arXiv, RSS feeds, RemoteOK, Product Hunt, YC)
        │  (bounded-concurrency async crawler)
        ▼
Raw documents ──► LLM Orchestrator (Gemini → Groq → DeepSeek fallback)
        │              (429/413 handling, backoff+jitter, chunking, schema validation)
        ▼
Entity Resolver (normalize → alias → exact → fuzzy → LLM-assisted)
        │
        ▼
Dedup + Storage (SQLite for dev / Postgres for prod, upsert-on-conflict)
        │
        ▼
Google Sheets export (6 tabs, batched writes)
```

## 3. Tech Stack

- **Python 3.11+**, `asyncio` / `aiohttp` / `httpx` for concurrent I/O
- **Playwright** (only for the JS-rendered YC directory adapter)
- **Pydantic v2** for canonical schemas and LLM-output validation
- **BeautifulSoup + lxml** for HTML parsing, **feedparser** for RSS/Atom
- **SQLAlchemy 2.0 (async)** over SQLite (dev) / Postgres (prod)
- **rapidfuzz** for fuzzy entity matching
- **gspread + google-auth** for Google Sheets export
- **structlog** for structured JSON logging
- **pytest / pytest-asyncio** for tests
- **Docker / docker-compose** for a reproducible run with Postgres + Redis

Every dependency above is used by at least one concrete module — nothing was
added "because AI." Notably, **no vector database** is used: nothing in this
pipeline requires semantic similarity search over embeddings; entity matching
is handled deterministically (normalization/alias/fuzzy) with an LLM only as
a last resort.

## 4. Installation

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# Only needed if you enable the YC startup adapter (JS-rendered page):
playwright install chromium
cp .env.example .env   # then fill in your API keys
```

## 5. Environment Variables

See [`.env.example`](.env.example) for the full list. At minimum you need:

- **One** of `GEMINI_API_KEY` / `GROQ_API_KEY` / `DEEPSEEK_API_KEY` (more = a
  real fallback chain instead of a single point of failure)
- `DATABASE_URL` (defaults to a local SQLite file — no setup needed for dev)
- `GOOGLE_SHEETS_SPREADSHEET_ID` + `GOOGLE_SERVICE_ACCOUNT_JSON` (only needed
  for the Sheets export step)
- `GITHUB_TOKEN` (optional — raises the GitHub API rate limit from 60/hr to
  5,000/hr for star-count enrichment)
- `PRODUCTHUNT_TOKEN` (optional — required only to enable the Products source)

## 6. Running Locally

```bash
python -m src.main run
```

This runs discovery → fetch → LLM extraction → entity resolution → storage
for every configured source and prints run metrics as JSON at the end.

## 7. Running Crawlers Individually

Each adapter is independently testable/runnable, e.g.:

```python
import asyncio
from src.crawlers.http_client import BoundedHttpClient
from src.crawlers.research.arxiv_adapter import ArxivAdapter

async def main():
    async with BoundedHttpClient() as http:
        adapter = ArxivAdapter(http, categories=["cs.AI"], max_results=50)
        async for doc in adapter.run():
            print(doc.title, doc.url)

asyncio.run(main())
```

## 8. Running LLM Extraction

The orchestrator is exercised automatically inside `src.pipeline.processing`.
To call it directly:

```python
from src.llm.orchestrator import LLMOrchestrator
from src.llm.gemini import GeminiProvider
from src.llm.chunking import ContentSections
from src.models.schemas import NewsContent

orch = LLMOrchestrator([GeminiProvider(api_key="...")])
content, provider, model = await orch.extract(
    sections=ContentSections(title="...", main_content="..."),
    schema=NewsContent,
    source_url="https://example.com/article",
)
```

## 9. Entity Resolution

```python
from src.entity_resolution.resolver import EntityResolver
resolver = EntityResolver.from_seed_file("data/seed/entities.json")
mapping = await resolver.resolve("OpenAI, Inc.")
# mapping.canonical_name == "OpenAI", method == EXACT_MATCH, confidence == 1.0
```

Every resolution is appended to `resolver.mapping_log` and written to the
`entity_mappings` table / "Entity Mapping Log" sheet tab for auditability.

## 10. Google Sheets Export

```bash
python -m src.main export-sheets
```

Creates (if missing) and populates six tabs: **Startups, Products, Research
Papers, Jobs, News, Entity Mapping Log**. Requires a Google Cloud service
account with the Sheets API enabled, shared as an editor on the target
spreadsheet, with its key file path set in `GOOGLE_SERVICE_ACCOUNT_JSON`.

## 11. Testing

```bash
pytest tests/ -q
```

50 tests cover: date/freshness parsing (including the "unverifiable dates are
never treated as fresh" rule), the full entity-resolution cascade, dedup-key
stability/idempotency, the chunker's priority ordering, schema validation
(nulls instead of fabrication), the LLM orchestrator's 429/413/fallback/
invalid-JSON-rejection behavior, and the HTTP client's retry semantics
against a real local test server (429 → retry, 5xx → retry+give up, 4xx →
no retry).

## 12. Scaling Strategy

The 500,000+ record requirement is architectural, not something this MVP
runs at that scale locally. See `docs/architecture.md` for the full
breakdown; in short: source adapters and LLM/crawler workers are stateless
and horizontally scalable behind a queue, Postgres replaces SQLite, and
per-domain rate limiting is what lets concurrency scale without abuse.

## 13. Failure Handling

- One failing source adapter never stops others (`BaseSourceAdapter.run()`
  failures are caught in `pipeline/ingestion.py`)
- HTTP 429/5xx → exponential backoff + jitter, capped retries (crawler layer)
- LLM 429 → backoff+jitter+retry; LLM 413 → payload shrink + retry; provider
  down → fall through to next provider in the chain
- Malformed LLM JSON or schema-invalid output is **rejected**, never stored
- All of the above is structured-logged with source/URL/stage/attempt/error

## 14. Anti-Bot Strategy

Sources were chosen to avoid this problem where possible (arXiv API, public
RSS feeds, RemoteOK's public JSON API — none require bypassing anti-bot
protection). Two sources that do require more than a plain HTTP GET are
handled honestly rather than faked:

- **Y Combinator's company directory** renders client-side — the adapter
  uses Playwright (headless Chromium) to render and read the hydrated DOM.
- **Product Hunt / large-scale startup-and-product data** behind an
  authenticated API is wired to the correct GraphQL shape and activates the
  moment a token is supplied — we do not scrape around the auth wall.

See `docs/architecture.md` for the full strategy and what a heavier scrape
(Playwright pool, proxy rotation, CAPTCHA-aware backoff) would require.

## 15. Data Integrity / Provenance

Every record's `source` block includes: source name, URL, collected_at
timestamp, HTTP status, content hash, extraction method, LLM provider/model,
and extraction confidence. Fields the LLM can't support from the given text
are `null` by explicit system-prompt instruction — the model is told never
to guess. Nothing here has ever been run against fabricated or synthetic
placeholder data presented as if it were live.

## 16. Limitations

- **This chat/sandbox environment used to build this repo has a restricted
  network egress allowlist** (package registries + GitHub only) — it cannot
  reach arXiv, news RSS feeds, or job boards. The 1,000+-record ingestion,
  the live LLM fallback chain, and the Google Sheets export have **not**
  been exercised end-to-end against live traffic from within that
  environment; they need to be run from a machine/CI runner with open
  network access and real API keys. Everything that doesn't require
  external network (unit tests, schema validation, retry/backoff logic
  against a local test server, dedup/entity-resolution logic) **has** been
  run and passes (`pytest -q` → 50/50).
- Product/startup bulk sourcing depends on either a Product Hunt developer
  token or Playwright-rendered YC scraping — no free, ToS-compliant,
  1,000+-record bulk source exists without one of those.
- GitHub star enrichment is rate-limited to 60 req/hour without a
  `GITHUB_TOKEN`.

## 17. Future Improvements

- Move the crawl/extraction/entity-resolution stages onto a real queue
  (Redis Streams / SQS) for independent horizontal scaling per stage
- Add a `crawl_runs`-keyed incremental/delta mode instead of full re-scans
- Expand source-adapter coverage (Crunchbase/PitchBook via paid API,
  additional job boards) using the existing `BaseSourceAdapter` interface
- Add an admin view over the Entity Mapping Log for manual correction of
  low-confidence fuzzy/LLM-assisted matches
