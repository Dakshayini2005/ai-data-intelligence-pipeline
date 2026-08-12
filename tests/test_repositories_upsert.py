import pytest
from sqlalchemy import select

from src.storage import repositories
from src.storage.database import StartupRow, build_engine, build_session_factory, init_models


@pytest.fixture
async def session_factory():
    engine = build_engine("sqlite+aiosqlite:///:memory:")
    await init_models(engine)
    yield build_session_factory(engine)
    await engine.dispose()


@pytest.mark.asyncio
async def test_upsert_inserts_new_row(session_factory):
    async with session_factory() as session:
        is_new = await repositories.upsert_startup(
            session, dedup_key="startup:acme", entity_name="Acme AI",
            canonical_entity_name="Acme AI", source_name="test", source_url="https://x",
            content_hash="h1", payload={"entity_name": "Acme AI"},
        )
        await session.commit()
        assert is_new is True

        rows = (await session.execute(select(StartupRow))).scalars().all()
        assert len(rows) == 1
        assert rows[0].entity_name == "Acme AI"


@pytest.mark.asyncio
async def test_upsert_second_write_updates_not_duplicates(session_factory):
    async with session_factory() as session:
        await repositories.upsert_startup(
            session, dedup_key="startup:acme", entity_name="Acme AI",
            canonical_entity_name="Acme AI", source_name="test", source_url="https://x",
            content_hash="h1", payload={"entity_name": "Acme AI", "employee_count": None},
        )
        await session.commit()

        # Re-run with an updated field (e.g. a fresher scrape found employee_count).
        is_new = await repositories.upsert_startup(
            session, dedup_key="startup:acme", entity_name="Acme AI",
            canonical_entity_name="Acme AI", source_name="test", source_url="https://x",
            content_hash="h2", payload={"entity_name": "Acme AI", "employee_count": "11-50"},
        )
        await session.commit()
        assert is_new is False

        rows = (await session.execute(select(StartupRow))).scalars().all()
        assert len(rows) == 1  # still exactly one row - not duplicated
        assert rows[0].content_hash == "h2"  # the row was updated in place
        assert rows[0].payload["employee_count"] == "11-50"


@pytest.mark.asyncio
async def test_upsert_different_dedup_keys_create_separate_rows(session_factory):
    async with session_factory() as session:
        await repositories.upsert_startup(
            session, dedup_key="startup:acme", entity_name="Acme AI",
            canonical_entity_name="Acme AI", source_name="test", source_url="https://x",
            content_hash="h1", payload={},
        )
        await repositories.upsert_startup(
            session, dedup_key="startup:beta", entity_name="Beta AI",
            canonical_entity_name="Beta AI", source_name="test", source_url="https://y",
            content_hash="h2", payload={},
        )
        await session.commit()

        rows = (await session.execute(select(StartupRow))).scalars().all()
        assert len(rows) == 2
