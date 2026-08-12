"""
Ingestion stage.

Runs a list of source adapters concurrently (bounded by the adapters' shared
BoundedHttpClient), applying the 24-hour freshness gate to news/jobs sources
only (bulk sources like arXiv/startups/products are not freshness-filtered -
they're evergreen catalogs, not a "what's new today" feed).

A failure in one adapter is caught and logged; it never stops the other
adapters from running (see BaseSourceAdapter contract).
"""
from __future__ import annotations

import asyncio
from typing import AsyncIterator

import structlog

from src.crawlers.base import BaseSourceAdapter, RawDocument
from src.extraction.date_parser import is_fresh, resolve_publication_date
from src.observability.logging import RunMetrics

log = structlog.get_logger(__name__)


async def ingest_source(
    adapter: BaseSourceAdapter, *, metrics: RunMetrics, freshness_gated: bool, freshness_window_hours: int = 24
) -> list[RawDocument]:
    docs: list[RawDocument] = []
    try:
        async for doc in adapter.run():
            metrics.bump(adapter.source_name, "pages_fetched")
            if not doc.ok:
                metrics.bump(adapter.source_name, "http_failures")
                log.warning("ingestion_doc_failed", source=adapter.source_name, url=doc.url, error=doc.error)
                continue

            if freshness_gated:
                published_raw = (doc.metadata or {}).get("published_raw") or (doc.metadata or {}).get("date")
                published_at = resolve_publication_date(visible_text=published_raw, html=doc.html)
                if not is_fresh(published_at, window_hours=freshness_window_hours):
                    metrics.bump(adapter.source_name, "freshness_failures")
                    continue
                doc.metadata["resolved_published_at"] = published_at.isoformat() if published_at else None

            docs.append(doc)
    except Exception as exc:  # noqa: BLE001 - one bad source must not crash the run
        log.error("ingestion_source_crashed", source=getattr(adapter, "source_name", "unknown"), error=str(exc))
    return docs


async def ingest_all(
    adapters: list[tuple[BaseSourceAdapter, bool]],  # (adapter, freshness_gated)
    *,
    metrics: RunMetrics,
    freshness_window_hours: int = 24,
) -> dict[str, list[RawDocument]]:
    tasks = {
        adapter.source_name: asyncio.create_task(
            ingest_source(adapter, metrics=metrics, freshness_gated=gated, freshness_window_hours=freshness_window_hours)
        )
        for adapter, gated in adapters
    }
    results = {}
    for source_name, task in tasks.items():
        results[source_name] = await task
    return results
