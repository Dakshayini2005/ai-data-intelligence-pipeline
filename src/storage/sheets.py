"""
Google Sheets export.

Writes exactly six tabs: Startups, Products, Research Papers, Jobs, News,
Entity Mapping Log. Uses a service account (GOOGLE_SERVICE_ACCOUNT_JSON env
var pointing at the key file) - never interactive OAuth, so this runs
unattended in a pipeline. Batched writes + tenacity retry keep this from
falling over on transient API errors at 1,000+ row scale.
"""
from __future__ import annotations

from typing import Any

import gspread
import structlog
from google.oauth2.service_account import Credentials
from tenacity import retry, stop_after_attempt, wait_exponential

log = structlog.get_logger(__name__)

_SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

TAB_SPECS: dict[str, list[str]] = {
    "Startups": [
        "entity_name", "canonical_entity_name", "website", "founded_year",
        "employee_count", "headquarters", "industry_tags", "funding_stage",
        "source_name", "source_url", "collected_at",
    ],
    "Products": [
        "product_name", "canonical_startup_name", "description", "product_url",
        "pricing_model", "category", "source_name", "source_url", "collected_at",
    ],
    "Research Papers": [
        "title", "authors", "paper_url", "arxiv_id", "github_url", "github_stars",
        "published_date", "categories", "source_name", "collected_at",
    ],
    "Jobs": [
        "title", "company", "canonical_company", "date", "location", "is_remote",
        "role_family", "job_url", "source_name", "collected_at",
    ],
    "News": [
        "headline", "summary", "article_url", "published_at", "author",
        "entities_mentioned", "source_name", "collected_at",
    ],
    "Entity Mapping Log": ["raw_name", "canonical_name", "method", "confidence", "resolved_at"],
}


class SheetsExporter:
    def __init__(self, *, spreadsheet_id: str, service_account_json_path: str, batch_size: int = 500):
        creds = Credentials.from_service_account_file(service_account_json_path, scopes=_SCOPES)
        self._client = gspread.authorize(creds)
        self._spreadsheet = self._client.open_by_key(spreadsheet_id)
        self.batch_size = batch_size

    def ensure_tabs(self) -> None:
        existing = {ws.title for ws in self._spreadsheet.worksheets()}
        for tab_name, headers in TAB_SPECS.items():
            if tab_name not in existing:
                ws = self._spreadsheet.add_worksheet(title=tab_name, rows=2000, cols=len(headers) + 2)
            else:
                ws = self._spreadsheet.worksheet(tab_name)
            ws.update("A1", [headers])

    @retry(stop=stop_after_attempt(4), wait=wait_exponential(multiplier=1, min=1, max=20))
    def _batch_append(self, tab_name: str, rows: list[list[Any]]) -> None:
        ws = self._spreadsheet.worksheet(tab_name)
        ws.append_rows(rows, value_input_option="RAW")

    def write_rows(self, tab_name: str, rows: list[dict[str, Any]]) -> int:
        """Row-validate against TAB_SPECS column order, then batch-write. Returns rows written."""
        headers = TAB_SPECS[tab_name]
        written = 0
        for i in range(0, len(rows), self.batch_size):
            batch = rows[i : i + self.batch_size]
            formatted = [[_stringify(row.get(col)) for col in headers] for row in batch]
            self._batch_append(tab_name, formatted)
            written += len(formatted)
            log.info("sheets_batch_written", tab=tab_name, count=len(formatted))
        return written


def _stringify(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value)
