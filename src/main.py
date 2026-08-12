"""
CLI entrypoint.

Usage:
    python -m src.main run              # full ingestion + extraction + storage
    python -m src.main export-sheets    # push current DB contents to Google Sheets
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys

from src.config.settings import get_settings
from src.pipeline.orchestration import run_pipeline


async def _run() -> None:
    settings = get_settings()
    metrics = await run_pipeline(settings)
    print(json.dumps(metrics.as_dict(), indent=2, default=str))


async def _export_sheets() -> None:
    from sqlalchemy import select

    from src.config.settings import get_settings
    from src.storage.database import (
        EntityMappingRow, JobRow, NewsRow, ProductRow, ResearchPaperRow, StartupRow,
        build_engine, build_session_factory,
    )
    from src.storage.sheets import SheetsExporter

    settings = get_settings()
    if not settings.sheets.spreadsheet_id or not settings.sheets.service_account_json_path:
        print("GOOGLE_SHEETS_SPREADSHEET_ID / GOOGLE_SERVICE_ACCOUNT_JSON not set in .env", file=sys.stderr)
        sys.exit(1)

    exporter = SheetsExporter(
        spreadsheet_id=settings.sheets.spreadsheet_id,
        service_account_json_path=settings.sheets.service_account_json_path,
        batch_size=settings.sheets.batch_size,
    )
    exporter.ensure_tabs()

    engine = build_engine(settings.database.url)
    session_factory = build_session_factory(engine)

    tab_model_map = {
        "Startups": StartupRow, "Products": ProductRow, "Research Papers": ResearchPaperRow,
        "Jobs": JobRow, "News": NewsRow, "Entity Mapping Log": EntityMappingRow,
    }
    async with session_factory() as session:
        for tab_name, model in tab_model_map.items():
            rows = (await session.execute(select(model))).scalars().all()
            flat_rows = [_flatten(row) for row in rows]
            written = exporter.write_rows(tab_name, flat_rows)
            print(f"{tab_name}: wrote {written} rows")


def _flatten(row) -> dict:
    data = {c.name: getattr(row, c.name) for c in row.__table__.columns if c.name not in ("id", "payload")}
    if hasattr(row, "payload") and isinstance(row.payload, dict):
        data.update(row.payload)
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Data Intelligence pipeline")
    parser.add_argument("command", choices=["run", "export-sheets"])
    args = parser.parse_args()

    if args.command == "run":
        asyncio.run(_run())
    elif args.command == "export-sheets":
        asyncio.run(_export_sheets())


if __name__ == "__main__":
    main()
