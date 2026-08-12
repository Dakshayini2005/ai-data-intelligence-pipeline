"""
Processing stage: RawDocument -> LLM extraction -> entity resolution ->
dedup key -> DB upsert.

This is where the "SOURCE -> FETCH -> RAW CONTENT -> EXTRACTION ->
VALIDATION -> NORMALIZATION -> ENTITY RESOLUTION -> STRUCTURED RECORD ->
STORAGE" pipeline from the assessment is actually implemented end to end.
"""
from __future__ import annotations

from typing import Type

import structlog
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from src.crawlers.base import RawDocument
from src.entity_resolution.resolver import EntityResolver
from src.llm.chunking import ContentSections
from src.llm.orchestrator import ExtractionFailedError, LLMOrchestrator
from src.models.schemas import (
    ExtractionMethod,
    JobContent,
    NewsContent,
    ProductContent,
    ResearchPaperContent,
    Source,
    StartupContent,
)
from src.observability.logging import RunMetrics
from src.storage import repositories
from src.storage.dedup import job_key, news_key, product_key, research_paper_key, startup_key

log = structlog.get_logger(__name__)

_SCHEMA_BY_TYPE: dict[str, Type[BaseModel]] = {
    "startup": StartupContent,
    "product": ProductContent,
    "research_paper": ResearchPaperContent,
    "job": JobContent,
    "news": NewsContent,
}


def _doc_to_sections(doc: RawDocument) -> ContentSections:
    return ContentSections(
        title=doc.title or "",
        headings=doc.headings,
        main_content=doc.visible_text or "",
        metadata="\n".join(f"{k}: {v}" for k, v in (doc.metadata or {}).items() if v),
    )


async def process_document(
    doc: RawDocument,
    *,
    record_type: str,
    orchestrator: LLMOrchestrator,
    resolver: EntityResolver,
    session: AsyncSession,
    metrics: RunMetrics,
) -> bool:
    """Returns True if a record was written (new or updated), False if rejected."""
    schema = _SCHEMA_BY_TYPE[record_type]
    sections = _doc_to_sections(doc)

    metrics.bump(doc.source_name, "llm_calls")
    try:
        content, provider, model = await orchestrator.extract(sections=sections, schema=schema, source_url=doc.url)
    except ExtractionFailedError as exc:
        metrics.bump(doc.source_name, "llm_failures")
        metrics.bump(doc.source_name, "records_rejected")
        log.error("processing_extraction_failed", url=doc.url, record_type=record_type, error=str(exc))
        return False

    source = Source(
        name=doc.source_name,
        url=doc.url,
        http_status=doc.http_status,
        content_hash=doc.content_hash,
        llm_provider=provider,
        llm_model=model,
        extraction_method=ExtractionMethod.HYBRID,
    )

    is_new = False
    if record_type == "startup":
        mapping = await resolver.resolve(content.entity_name)
        metrics.bump(doc.source_name, "entity_matches")
        content.canonical_entity_name = mapping.canonical_name
        dedup_key = startup_key(entity_name=mapping.canonical_name, domain=content.website)
        is_new = await repositories.upsert_startup(
            session, dedup_key=dedup_key, entity_name=content.entity_name,
            canonical_entity_name=mapping.canonical_name, source_name=source.name, source_url=source.url,
            content_hash=source.content_hash, payload=content.model_dump(mode="json"),
        )
        await repositories.insert_entity_mapping(
            session, raw_name=mapping.raw_name, canonical_name=mapping.canonical_name,
            method=mapping.method.value, confidence=mapping.confidence,
        )

    elif record_type == "product":
        canonical_company = None
        if content.startup_name:
            mapping = await resolver.resolve(content.startup_name)
            canonical_company = mapping.canonical_name
            content.canonical_startup_name = canonical_company
            await repositories.insert_entity_mapping(
                session, raw_name=mapping.raw_name, canonical_name=mapping.canonical_name,
                method=mapping.method.value, confidence=mapping.confidence,
            )
        dedup_key = product_key(product_name=content.product_name, company_name=canonical_company)
        is_new = await repositories.upsert_product(
            session, dedup_key=dedup_key, product_name=content.product_name,
            canonical_startup_name=canonical_company, source_name=source.name, source_url=source.url,
            content_hash=source.content_hash, payload=content.model_dump(mode="json"),
        )

    elif record_type == "research_paper":
        dedup_key = research_paper_key(arxiv_id=content.arxiv_id, paper_url=content.paper_url)
        is_new = await repositories.upsert_research_paper(
            session, dedup_key=dedup_key, title=content.title, github_url=content.github_url,
            github_stars=content.github_stars, published_date=content.published_date,
            source_name=source.name, source_url=source.url, content_hash=source.content_hash,
            payload=content.model_dump(mode="json"),
        )

    elif record_type == "job":
        mapping = await resolver.resolve(content.company)
        metrics.bump(doc.source_name, "entity_matches")
        content.canonical_company = mapping.canonical_name
        dedup_key = job_key(job_url=content.job_url)
        is_new = await repositories.upsert_job(
            session, dedup_key=dedup_key, title=content.title, canonical_company=mapping.canonical_name,
            published_date=content.date, source_name=source.name, source_url=source.url,
            content_hash=source.content_hash, payload=content.model_dump(mode="json"),
        )
        await repositories.insert_entity_mapping(
            session, raw_name=mapping.raw_name, canonical_name=mapping.canonical_name,
            method=mapping.method.value, confidence=mapping.confidence,
        )

    elif record_type == "news":
        dedup_key = news_key(article_url=content.article_url, source_name=source.name)
        is_new = await repositories.upsert_news(
            session, dedup_key=dedup_key, headline=content.headline, published_date=content.published_at,
            source_name=source.name, source_url=source.url, content_hash=source.content_hash,
            payload=content.model_dump(mode="json"),
        )
    else:
        raise ValueError(f"Unknown record_type: {record_type}")

    if is_new:
        metrics.bump(doc.source_name, "records_extracted")
    else:
        metrics.bump(doc.source_name, "duplicates")
    return True
