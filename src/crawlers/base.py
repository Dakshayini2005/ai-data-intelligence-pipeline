"""
Base source-adapter interface.

Every data source (startup directory, product directory, arXiv, a news
RSS feed, a job board) implements this interface. The pipeline orchestrator
only ever talks to `BaseSourceAdapter` - it doesn't know or care how any
individual source works internally. This is what makes the crawler layer
horizontally extensible: adding source #11 means writing one new adapter
class, not touching the pipeline.

A failure inside one adapter's discover/fetch/parse must never propagate
uncaught into the orchestrator - adapters should catch what they can and
yield RawDocument(ok=False, error=...) instead, so one broken source can't
take down a run touching 10 other sources.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import AsyncIterator, Optional

from src.crawlers.http_client import BoundedHttpClient


@dataclass
class RawDocument:
    """Output of fetch()+parse() - not yet validated or LLM-extracted."""

    source_name: str
    url: str
    ok: bool
    html: Optional[str] = None
    visible_text: Optional[str] = None
    title: Optional[str] = None
    headings: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    http_status: Optional[int] = None
    content_hash: Optional[str] = None
    error: Optional[str] = None


class BaseSourceAdapter(ABC):
    """Common interface every source adapter must implement."""

    source_name: str

    def __init__(self, http_client: BoundedHttpClient):
        self.http = http_client

    @abstractmethod
    async def discover(self) -> AsyncIterator[str]:
        """Yield candidate URLs to fetch (e.g. listing-page links, API result IDs)."""
        raise NotImplementedError
        yield  # pragma: no cover - makes this an async generator for subclasses

    @abstractmethod
    async def fetch(self, url: str) -> RawDocument:
        """Fetch a single URL and return a RawDocument (ok=False on failure, never raises)."""
        raise NotImplementedError

    def parse(self, doc: RawDocument) -> RawDocument:
        """Optional post-fetch parsing hook. Default: pass through unchanged."""
        return doc

    def validate(self, doc: RawDocument) -> bool:
        """Cheap sanity check before spending an LLM call on this document."""
        return doc.ok and bool(doc.visible_text or doc.html)

    async def run(self) -> AsyncIterator[RawDocument]:
        """Default discover -> fetch -> parse -> validate pipeline for this source."""
        async for url in self.discover():
            doc = await self.fetch(url)
            doc = self.parse(doc)
            if self.validate(doc):
                yield doc
