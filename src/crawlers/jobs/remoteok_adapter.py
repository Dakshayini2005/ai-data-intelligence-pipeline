"""
RemoteOK adapter - uses RemoteOK's public JSON API (https://remoteok.com/api),
no auth required. First element of the response is metadata, not a job - skip it.
"""
from __future__ import annotations

import json
from typing import AsyncIterator

from src.crawlers.base import BaseSourceAdapter, RawDocument
from src.models.schemas import Source

_API_URL = "https://remoteok.com/api"


class RemoteOkAdapter(BaseSourceAdapter):
    source_name = "remoteok"

    def __init__(self, http_client, *, tag_filter: str | None = "ai"):
        super().__init__(http_client)
        self.tag_filter = tag_filter

    async def discover(self) -> AsyncIterator[str]:
        yield _API_URL

    async def fetch(self, url: str) -> RawDocument:
        result = await self.http.fetch(url)
        return RawDocument(
            source_name=self.source_name, url=url, ok=result.ok, html=result.text,
            http_status=result.status, error=result.error,
        )

    async def run(self):
        page = await self.fetch(_API_URL)
        if not page.ok or not page.html:
            yield page
            return
        try:
            jobs = json.loads(page.html)
        except json.JSONDecodeError:
            yield RawDocument(source_name=self.source_name, url=_API_URL, ok=False, error="invalid_json")
            return

        for job in jobs:
            if not isinstance(job, dict) or "id" not in job:
                continue  # skip the leading legal/metadata object
            tags = [t.lower() for t in job.get("tags", [])]
            if self.tag_filter and self.tag_filter not in tags and self.tag_filter not in (job.get("position", "").lower()):
                continue
            url = job.get("url") or f"https://remoteok.com/remote-jobs/{job['id']}"
            yield RawDocument(
                source_name=self.source_name,
                url=url,
                ok=True,
                title=job.get("position"),
                visible_text=job.get("description"),
                metadata={
                    "company": job.get("company"),
                    "location": job.get("location"),
                    "date": job.get("date"),
                    "tags": job.get("tags", []),
                    "salary_min": job.get("salary_min"),
                    "salary_max": job.get("salary_max"),
                },
                content_hash=Source.hash_content(url),
            )
