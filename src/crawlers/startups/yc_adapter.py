"""
Y Combinator company-directory adapter.

ycombinator.com/companies renders its listing client-side (JSON hydrated into
a JS SPA) - a plain aiohttp GET returns an (almost) empty shell, not the
company list. Per the NON-NEGOTIABLE DATA INTEGRITY RULE, we do not pretend
a static-HTTP fetch succeeded here. This adapter uses Playwright (headless
Chromium) to render the page and read the hydrated JSON out of the DOM,
which is the technically honest way to source this particular site.

Playwright needs `playwright install chromium` run once post-`pip install`
(see README -> Installation). This adapter is intentionally isolated from
the aiohttp-based BoundedHttpClient used everywhere else, since Playwright
has its own browser-context concurrency model.
"""
from __future__ import annotations

import json
from typing import AsyncIterator, Optional

from src.crawlers.base import BaseSourceAdapter, RawDocument
from src.models.schemas import Source

_DIRECTORY_URL = "https://www.ycombinator.com/companies"


class YCombinatorAdapter(BaseSourceAdapter):
    source_name = "yc_directory"

    def __init__(self, http_client, *, max_scroll_batches: int = 40):
        super().__init__(http_client)
        self.max_scroll_batches = max_scroll_batches

    async def discover(self) -> AsyncIterator[str]:
        yield _DIRECTORY_URL

    async def fetch(self, url: str) -> RawDocument:
        raise NotImplementedError("YCombinatorAdapter renders via Playwright in run(), not plain HTTP GET")

    async def run(self):
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            yield RawDocument(
                source_name=self.source_name, url=_DIRECTORY_URL, ok=False,
                error="playwright_not_installed: run `pip install playwright && playwright install chromium`",
            )
            return

        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True)
                page = await browser.new_page()
                await page.goto(_DIRECTORY_URL, wait_until="networkidle", timeout=30000)

                seen_count = 0
                for _ in range(self.max_scroll_batches):
                    await page.mouse.wheel(0, 4000)
                    await page.wait_for_timeout(500)
                    cards = await page.query_selector_all("a[href^='/companies/']")
                    if len(cards) == seen_count:
                        break  # no new companies loaded - reached the end
                    seen_count = len(cards)

                cards = await page.query_selector_all("a[href^='/companies/']")
                for card in cards:
                    href = await card.get_attribute("href")
                    name = (await card.inner_text() or "").strip()
                    if not href or not name:
                        continue
                    company_url = f"https://www.ycombinator.com{href}"
                    yield RawDocument(
                        source_name=self.source_name,
                        url=company_url,
                        ok=True,
                        title=name,
                        content_hash=Source.hash_content(company_url),
                        metadata={"rendered_via": "playwright"},
                    )
                await browser.close()
        except Exception as exc:  # noqa: BLE001 - a single source failure must not crash the run
            yield RawDocument(
                source_name=self.source_name, url=_DIRECTORY_URL, ok=False, error=f"playwright_error: {exc}"
            )
