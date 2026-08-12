"""
Repository layer - idempotent (upsert-on-conflict) writes.

Every insert goes through `dedup_key`'s UniqueConstraint; a second pipeline
run over the same content updates metadata (e.g. fresher github_stars,
collected_at) instead of creating a duplicate row.

The upsert is a single atomic `INSERT ... ON CONFLICT (dedup_key) DO UPDATE`
statement, not a "check-then-branch". The dialect (sqlite vs postgresql) is
detected from the session's bind at call time, so the exact same code path
is correct and race-free under concurrent writers on either backend - no
manual swap needed when moving from SQLite (dev) to Postgres (prod).
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.storage.database import (
    EntityMappingRow,
    JobRow,
    NewsRow,
    ProductRow,
    ResearchPaperRow,
    StartupRow,
)

_INSERT_BUILDERS = {
    "sqlite": sqlite_insert,
    "postgresql": postgresql_insert,
}


async def _upsert(session: AsyncSession, model, values: dict) -> bool:
    """
    Atomic upsert keyed on `dedup_key`. Returns True if a new row was
    inserted, False if an existing row was updated (i.e. this was a
    duplicate on re-run).
    """
    dialect_name = session.bind.dialect.name
    try:
        insert_fn = _INSERT_BUILDERS[dialect_name]
    except KeyError as exc:
        raise NotImplementedError(
            f"No upsert implementation for dialect '{dialect_name}'. "
            f"Supported: {list(_INSERT_BUILDERS)}. Add one in storage/repositories.py."
        ) from exc

    # Was there already a row with this dedup_key? (only used for the
    # return value / duplicate-count metric - the write itself doesn't
    # depend on this check, so it's not a race condition.)
    existing = await session.scalar(select(model.id).where(model.dedup_key == values["dedup_key"]))

    update_cols = {k: v for k, v in values.items() if k != "dedup_key"}
    stmt = insert_fn(model).values(**values)
    stmt = stmt.on_conflict_do_update(
        index_elements=[model.dedup_key],
        set_=update_cols,
    )
    await session.execute(stmt)
    return existing is None


async def upsert_startup(session: AsyncSession, **values) -> bool:
    return await _upsert(session, StartupRow, values)


async def upsert_product(session: AsyncSession, **values) -> bool:
    return await _upsert(session, ProductRow, values)


async def upsert_research_paper(session: AsyncSession, **values) -> bool:
    return await _upsert(session, ResearchPaperRow, values)


async def upsert_job(session: AsyncSession, **values) -> bool:
    return await _upsert(session, JobRow, values)


async def upsert_news(session: AsyncSession, **values) -> bool:
    return await _upsert(session, NewsRow, values)


async def insert_entity_mapping(session: AsyncSession, *, raw_name, canonical_name, method, confidence) -> None:
    session.add(
        EntityMappingRow(raw_name=raw_name, canonical_name=canonical_name, method=method, confidence=confidence)
    )


async def count_all(session: AsyncSession) -> dict[str, int]:
    counts = {}
    for name, model in [
        ("startups", StartupRow), ("products", ProductRow), ("research_papers", ResearchPaperRow),
        ("jobs", JobRow), ("news", NewsRow),
    ]:
        counts[name] = await session.scalar(select(func.count()).select_from(model))
    return counts
