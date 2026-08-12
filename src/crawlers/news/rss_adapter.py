"""
Generic RSS/Atom source adapter.

Most reputable AI news outlets and several job boards expose an RSS/Atom
feed with pagination-free, structured, stable URLs - exactly the kind of
source this project should prioritize (see SOURCE STRATEGY). One adapter
class, configured with a feed URL, covers any number of sources instead of
writing bespoke bespoke HTML scrapers per site.

For sources with NO feed and heavy anti-bot protection (e.g. some job
boards behind Cloudflare/JS challenges), see docs/architecture.md section
"Anti-Bot Strategy" - those require a Playwright-based adapter and are
intentionally out of scope for the accessible-source-first MVP.
"""
from __future__ import annotations

from typing import AsyncIterator

import feedparser

from src.crawlers.base import BaseSourceAdapter, RawDocument
from src.extraction.html_parser import get_visible_text
from src.models.schemas import Source


class RssAdapter(BaseSourceAdapter):
    """One instance per feed. Set `source_name` per site when constructing."""

    def __init__(self, http_client, *, source_name: str, feed_url: str, max_items: int = 100):
        super().__init__(http_client)
        self.source_name = source_name
        self.feed_url = feed_url
        self.max_items = max_items

    async def discover(self) -> AsyncIterator[str]:
        yield self.feed_url

    async def fetch(self, url: str) -> RawDocument:
        result = await self.http.fetch(url)
        return RawDocument(
            source_name=self.source_name, url=url, ok=result.ok, html=result.text,
            http_status=result.status, error=result.error,
        )

    async def run(self):
        """Override: one feed URL expands into many entry documents."""
        feed_doc = await self.fetch(self.feed_url)
        if not feed_doc.ok or not feed_doc.html:
            yield feed_doc
            return

        parsed = feedparser.parse(feed_doc.html)
        for entry in parsed.entries[: self.max_items]:
            link = entry.get("link")
            if not link:
                continue
            summary_html = entry.get("summary", "") or entry.get("description", "")
            visible_text = get_visible_text(summary_html, limit=3000) if summary_html else None
            published = entry.get("published") or entry.get("updated")

            yield RawDocument(
                source_name=self.source_name,
                url=link,
                ok=True,
                title=entry.get("title"),
                visible_text=visible_text,
                metadata={
                    "published_raw": published,
                    "author": entry.get("author"),
                    "tags": [t.get("term") for t in entry.get("tags", [])] if entry.get("tags") else [],
                },
                content_hash=Source.hash_content(link),
            )
