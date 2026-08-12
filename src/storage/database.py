"""
Storage layer: async SQLAlchemy engine/session + normalized schema.

Defaults to SQLite (aiosqlite) for zero-setup local runs; set DATABASE_URL to
a Postgres DSN (postgresql+asyncpg://...) for anything beyond local dev -
Postgres is the recommended production store (see docs/architecture.md).
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, String, Boolean, UniqueConstraint
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    from datetime import timezone

    return datetime.now(timezone.utc)


class CrawlRun(Base):
    __tablename__ = "crawl_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pages_discovered: Mapped[int] = mapped_column(Integer, default=0)
    pages_fetched: Mapped[int] = mapped_column(Integer, default=0)
    records_extracted: Mapped[int] = mapped_column(Integer, default=0)
    records_rejected: Mapped[int] = mapped_column(Integer, default=0)
    duplicates_skipped: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str | None] = mapped_column(String, nullable=True)


class SourceDocument(Base):
    """Raw fetched document, kept for provenance / re-processing, before LLM extraction."""

    __tablename__ = "source_documents"
    __table_args__ = (
        Index("ix_source_documents_content_hash", "content_hash"),
        Index("ix_source_documents_url", "url"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_name: Mapped[str] = mapped_column(String, index=True)
    url: Mapped[str] = mapped_column(String)
    content_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(String, nullable=True)


class Entity(Base):
    __tablename__ = "entities"
    __table_args__ = (UniqueConstraint("canonical_name", name="uq_entities_canonical_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    canonical_name: Mapped[str] = mapped_column(String, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class EntityMappingRow(Base):
    __tablename__ = "entity_mappings"
    __table_args__ = (Index("ix_entity_mappings_raw_name", "raw_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    raw_name: Mapped[str] = mapped_column(String)
    canonical_name: Mapped[str] = mapped_column(String, index=True)
    method: Mapped[str] = mapped_column(String)
    confidence: Mapped[float] = mapped_column(Float)
    resolved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


def _record_columns():
    """Shared provenance/dedup columns mixed into every record table."""
    return dict(
        id=mapped_column(Integer, primary_key=True, autoincrement=True),
        dedup_key=mapped_column(String, index=True),
        source_name=mapped_column(String, index=True),
        source_url=mapped_column(String),
        collected_at=mapped_column(DateTime(timezone=True), default=_now, index=True),
        content_hash=mapped_column(String, index=True, nullable=True),
        llm_provider=mapped_column(String, nullable=True),
        llm_model=mapped_column(String, nullable=True),
        extraction_confidence=mapped_column(Float, nullable=True),
        payload=mapped_column(JSON),  # full validated Pydantic content, for fields not worth their own column
    )


class StartupRow(Base):
    __tablename__ = "startups"
    __table_args__ = (UniqueConstraint("dedup_key", name="uq_startups_dedup_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedup_key: Mapped[str] = mapped_column(String, index=True)
    entity_name: Mapped[str] = mapped_column(String)
    canonical_entity_name: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    source_name: Mapped[str] = mapped_column(String, index=True)
    source_url: Mapped[str] = mapped_column(String)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    content_hash: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON)


class ProductRow(Base):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("dedup_key", name="uq_products_dedup_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedup_key: Mapped[str] = mapped_column(String, index=True)
    product_name: Mapped[str] = mapped_column(String)
    canonical_startup_name: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    source_name: Mapped[str] = mapped_column(String, index=True)
    source_url: Mapped[str] = mapped_column(String)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    content_hash: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON)


class ResearchPaperRow(Base):
    __tablename__ = "research_papers"
    __table_args__ = (UniqueConstraint("dedup_key", name="uq_research_papers_dedup_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedup_key: Mapped[str] = mapped_column(String, index=True)  # arxiv_id or canonical paper URL
    title: Mapped[str] = mapped_column(String)
    github_url: Mapped[str | None] = mapped_column(String, nullable=True)
    github_stars: Mapped[int | None] = mapped_column(Integer, nullable=True)
    published_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True, nullable=True)
    source_name: Mapped[str] = mapped_column(String, index=True)
    source_url: Mapped[str] = mapped_column(String)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    content_hash: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON)


class JobRow(Base):
    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("dedup_key", name="uq_jobs_dedup_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedup_key: Mapped[str] = mapped_column(String, index=True)
    title: Mapped[str] = mapped_column(String)
    canonical_company: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    published_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True, nullable=True)
    source_name: Mapped[str] = mapped_column(String, index=True)
    source_url: Mapped[str] = mapped_column(String)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    content_hash: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON)


class NewsRow(Base):
    __tablename__ = "news"
    __table_args__ = (UniqueConstraint("dedup_key", name="uq_news_dedup_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedup_key: Mapped[str] = mapped_column(String, index=True)
    headline: Mapped[str] = mapped_column(String)
    published_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True, nullable=True)
    source_name: Mapped[str] = mapped_column(String, index=True)
    source_url: Mapped[str] = mapped_column(String)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    content_hash: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    payload: Mapped[dict] = mapped_column(JSON)


def build_engine(database_url: str, *, echo: bool = False):
    return create_async_engine(database_url, echo=echo)


def build_session_factory(engine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_models(engine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
