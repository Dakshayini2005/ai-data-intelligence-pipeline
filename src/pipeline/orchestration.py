"""
Pipeline orchestration.

Builds the full adapter set from the source registry, runs ingestion,
fans documents out to the processing stage (LLM extraction + entity
resolution + storage), and reports run metrics. This is the module
`main.py` calls.
"""
from __future__ import annotations

import asyncio

import structlog

from src.config.settings import Settings
from src.config.sources import (
    ARXIV_CATEGORIES,
    JOB_JSON_SOURCES,
    JOB_RSS_FEEDS,
    NEWS_FEEDS,
)
from src.crawlers.http_client import BoundedHttpClient
from src.crawlers.jobs.remoteok_adapter import RemoteOkAdapter
from src.crawlers.news.rss_adapter import RssAdapter
from src.crawlers.products.producthunt_adapter import ProductHuntAdapter
from src.crawlers.research.arxiv_adapter import ArxivAdapter
from src.crawlers.startups.yc_adapter import YCombinatorAdapter
from src.entity_resolution.resolver import EntityResolver
from src.llm.deepseek import DeepSeekProvider
from src.llm.gemini import GeminiProvider
from src.llm.groq import GroqProvider
from src.llm.orchestrator import LLMOrchestrator
from src.observability.logging import RunMetrics, configure_logging
from src.pipeline.ingestion import ingest_all
from src.pipeline.processing import process_document
from src.storage.database import build_engine, build_session_factory, init_models

log = structlog.get_logger(__name__)


def build_llm_orchestrator(settings: Settings) -> LLMOrchestrator:
    providers = []
    if settings.llm.gemini_api_key:
        providers.append(GeminiProvider(settings.llm.gemini_api_key, settings.llm.gemini_model))
    if settings.llm.groq_api_key:
        providers.append(GroqProvider(settings.llm.groq_api_key, settings.llm.groq_model))
    if settings.llm.deepseek_api_key:
        providers.append(DeepSeekProvider(settings.llm.deepseek_api_key, settings.llm.deepseek_model))
    if not providers:
        raise RuntimeError(
            "No LLM provider configured. Set at least one of GEMINI_API_KEY, "
            "GROQ_API_KEY, DEEPSEEK_API_KEY in .env."
        )
    return LLMOrchestrator(
        providers,
        max_retries_per_provider=settings.llm.max_retries,
        base_backoff_seconds=settings.llm.base_backoff_seconds,
        max_backoff_seconds=settings.llm.max_backoff_seconds,
        max_input_chars=settings.llm.max_input_chars,
    )


async def run_pipeline(settings: Settings) -> RunMetrics:
    configure_logging(settings.log_level)
    metrics = RunMetrics()

    engine = build_engine(settings.database.url, echo=settings.database.echo)
    await init_models(engine)
    session_factory = build_session_factory(engine)

    resolver = EntityResolver.from_seed_file("data/seed/entities.json")
    orchestrator = build_llm_orchestrator(settings)

    async with BoundedHttpClient(
        global_concurrency=settings.crawler.global_concurrency,
        per_domain_concurrency=settings.crawler.per_domain_concurrency,
        timeout_seconds=settings.crawler.request_timeout_seconds,
        max_retries=settings.crawler.max_retries,
        base_backoff_seconds=settings.crawler.base_backoff_seconds,
        user_agent=settings.crawler.user_agent,
    ) as http_client:

        adapters: list[tuple] = [
            (ArxivAdapter(http_client, categories=ARXIV_CATEGORIES, max_results=50), False),
            (ProductHuntAdapter(http_client, api_token=settings.__dict__.get("producthunt_token")), False),
            (YCombinatorAdapter(http_client), False),
        ]
        for feed in NEWS_FEEDS:
            adapters.append((RssAdapter(http_client, **feed), True))
        for feed in JOB_RSS_FEEDS:
            adapters.append((RssAdapter(http_client, **feed), True))
        for job_src in JOB_JSON_SOURCES:
            adapters.append((RemoteOkAdapter(http_client, tag_filter=job_src.get("tag_filter")), True))

        docs_by_source = await ingest_all(
            adapters, metrics=metrics, freshness_window_hours=settings.crawler.freshness_window_hours
        )

        record_type_by_source = _build_record_type_map()

        async with session_factory() as session:
            for source_name, docs in docs_by_source.items():
                record_type = record_type_by_source.get(source_name)
                if not record_type:
                    log.warning("no_record_type_mapping", source=source_name)
                    continue
                for doc in docs:
                    await process_document(
                        doc, record_type=record_type, orchestrator=orchestrator,
                        resolver=resolver, session=session, metrics=metrics,
                    )
                await session.commit()

    log.info("pipeline_run_complete", metrics=metrics.as_dict())
    return metrics


def _build_record_type_map() -> dict[str, str]:
    mapping = {"arxiv": "research_paper", "producthunt": "product", "yc_directory": "startup", "remoteok": "job"}
    for feed in NEWS_FEEDS:
        mapping[feed["source_name"]] = "news"
    for feed in JOB_RSS_FEEDS:
        mapping[feed["source_name"]] = "job"
    return mapping
