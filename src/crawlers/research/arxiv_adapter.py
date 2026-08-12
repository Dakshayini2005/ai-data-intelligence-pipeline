"""
arXiv research-paper adapter.

Uses arXiv's public Atom API (https://export.arxiv.org/api/query) - no key
required, explicitly permitted for programmatic access, paginated, stable.
This is the primary path to 1,000+ legitimate research-paper records:
paginate `start` in batches of `page_size` across one or more `search_query`
categories (e.g. cs.AI, cs.LG, cs.CL) until the target count is reached.
"""
from __future__ import annotations

import re
from typing import AsyncIterator
from urllib.parse import quote
from xml.etree import ElementTree as ET

from src.crawlers.base import BaseSourceAdapter, RawDocument
from src.models.schemas import Source

_ATOM_NS = "{http://www.w3.org/2005/Atom}"
_ARXIV_NS = "{http://arxiv.org/schemas/atom}"
_API_URL = "https://export.arxiv.org/api/query"


class ArxivAdapter(BaseSourceAdapter):
    source_name = "arxiv"

    def __init__(self, http_client, *, categories: list[str], page_size: int = 100, max_results: int = 1200):
        super().__init__(http_client)
        self.categories = categories
        self.page_size = page_size
        self.max_results = max_results

    async def discover(self) -> AsyncIterator[str]:
        """
        arXiv's API returns a *feed* of multiple papers per request, not one
        URL per paper - so `discover` yields query URLs, and `fetch`+`parse`
        expand each into multiple RawDocuments. We override `run()` below to
        account for this one-to-many shape (the base class assumes 1:1).
        """
        query = " OR ".join(f"cat:{c}" for c in self.categories)
        encoded_query = quote(query, safe="")
        for start in range(0, self.max_results, self.page_size):
            yield (
                f"{_API_URL}?search_query={encoded_query}&start={start}"
                f"&max_results={self.page_size}&sortBy=submittedDate&sortOrder=descending"
            )

    async def fetch(self, url: str) -> RawDocument:
        result = await self.http.fetch(url)
        return RawDocument(
            source_name=self.source_name,
            url=url,
            ok=result.ok,
            html=result.text,
            http_status=result.status,
            content_hash=Source.hash_content(result.text) if result.text else None,
            error=result.error,
        )

    async def run(self):
        """Override: one query URL expands into many paper documents."""
        async for query_url in self.discover():
            page = await self.fetch(query_url)
            if not page.ok or not page.html:
                yield page
                continue
            for entry_doc in self._parse_feed(page.html, query_url):
                yield entry_doc

    def _parse_feed(self, xml_text: str, source_url: str) -> list[RawDocument]:
        docs: list[RawDocument] = []
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return docs

        for entry in root.findall(f"{_ATOM_NS}entry"):
            title_el = entry.find(f"{_ATOM_NS}title")
            summary_el = entry.find(f"{_ATOM_NS}summary")
            id_el = entry.find(f"{_ATOM_NS}id")
            published_el = entry.find(f"{_ATOM_NS}published")
            authors = [
                a.find(f"{_ATOM_NS}name").text
                for a in entry.findall(f"{_ATOM_NS}author")
                if a.find(f"{_ATOM_NS}name") is not None
            ]
            categories = [c.get("term") for c in entry.findall(f"{_ATOM_NS}category") if c.get("term")]

            paper_url = id_el.text.strip() if id_el is not None else source_url
            arxiv_id_match = re.search(r"abs/([\w.\-]+)", paper_url)
            github_url = None
            comment_el = entry.find(f"{_ARXIV_NS}comment")
            if comment_el is not None and comment_el.text:
                gh_match = re.search(r"https?://github\.com/[\w\-./]+", comment_el.text)
                if gh_match:
                    github_url = gh_match.group(0).rstrip(".,)")

            metadata = {
                "authors": authors,
                "categories": categories,
                "arxiv_id": arxiv_id_match.group(1) if arxiv_id_match else None,
                "github_url": github_url,
                "published": published_el.text if published_el is not None else None,
            }

            docs.append(
                RawDocument(
                    source_name=self.source_name,
                    url=paper_url,
                    ok=True,
                    title=title_el.text.strip() if title_el is not None else None,
                    visible_text=summary_el.text.strip() if summary_el is not None else None,
                    metadata=metadata,
                    content_hash=Source.hash_content(paper_url),
                )
            )
        return docs
