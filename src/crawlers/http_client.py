"""
Bounded-concurrency async HTTP client.

- Global semaphore caps total in-flight requests.
- Per-domain semaphore caps requests to any single host (politeness / anti-bot hygiene).
- Retries with exponential backoff + jitter on transient failures (429, 5xx, timeouts).
- A failure on one request never raises past `fetch()` un-annotated - callers
  get a FetchResult with success/failure so one bad source can't crash a run.
"""
from __future__ import annotations

import asyncio
import random
import time
from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import urlparse

import aiohttp
import structlog

log = structlog.get_logger(__name__)


@dataclass
class FetchResult:
    url: str
    ok: bool
    status: int | None = None
    text: str | None = None
    error: str | None = None
    elapsed_seconds: float = 0.0
    attempts: int = 0


class BoundedHttpClient:
    def __init__(
        self,
        *,
        global_concurrency: int = 50,
        per_domain_concurrency: int = 5,
        timeout_seconds: float = 20.0,
        max_retries: int = 3,
        base_backoff_seconds: float = 1.0,
        user_agent: str = "AIDataIntelBot/1.0",
    ) -> None:
        self._global_sem = asyncio.Semaphore(global_concurrency)
        self._domain_sems: dict[str, asyncio.Semaphore] = defaultdict(
            lambda: asyncio.Semaphore(per_domain_concurrency)
        )
        self._timeout = aiohttp.ClientTimeout(total=timeout_seconds)
        self._max_retries = max_retries
        self._base_backoff = base_backoff_seconds
        self._headers = {"User-Agent": user_agent}
        self._session: aiohttp.ClientSession | None = None

    async def __aenter__(self) -> "BoundedHttpClient":
        self._session = aiohttp.ClientSession(timeout=self._timeout, headers=self._headers)
        return self

    async def __aexit__(self, *exc_info) -> None:
        if self._session:
            await self._session.close()

    async def fetch(self, url: str) -> FetchResult:
        domain = urlparse(url).netloc
        domain_sem = self._domain_sems[domain]
        start = time.monotonic()
        attempts = 0
        last_error: str | None = None
        last_status: int | None = None

        async with self._global_sem, domain_sem:
            for attempt in range(1, self._max_retries + 1):
                attempts = attempt
                try:
                    assert self._session is not None
                    async with self._session.get(url) as resp:
                        last_status = resp.status
                        if resp.status == 429:
                            retry_after = resp.headers.get("Retry-After")
                            delay = float(retry_after) if retry_after else self._backoff(attempt)
                            log.warning("http_429_backoff", url=url, attempt=attempt, delay=round(delay, 2))
                            await asyncio.sleep(delay)
                            continue
                        if resp.status >= 500:
                            delay = self._backoff(attempt)
                            log.warning("http_5xx_backoff", url=url, status=resp.status, attempt=attempt)
                            await asyncio.sleep(delay)
                            continue
                        if resp.status >= 400:
                            text = await resp.text(errors="ignore")
                            return FetchResult(
                                url=url, ok=False, status=resp.status, text=text,
                                error=f"HTTP {resp.status}", elapsed_seconds=time.monotonic() - start,
                                attempts=attempts,
                            )
                        text = await resp.text(errors="ignore")
                        return FetchResult(
                            url=url, ok=True, status=resp.status, text=text,
                            elapsed_seconds=time.monotonic() - start, attempts=attempts,
                        )
                except asyncio.TimeoutError:
                    last_error = "timeout"
                    log.warning("http_timeout", url=url, attempt=attempt)
                    await asyncio.sleep(self._backoff(attempt))
                except aiohttp.ClientError as exc:
                    last_error = str(exc)
                    log.warning("http_client_error", url=url, attempt=attempt, error=str(exc))
                    await asyncio.sleep(self._backoff(attempt))

        return FetchResult(
            url=url, ok=False, status=last_status, error=last_error or "max_retries_exhausted",
            elapsed_seconds=time.monotonic() - start, attempts=attempts,
        )

    def _backoff(self, attempt: int) -> float:
        exp = min(self._base_backoff * (2 ** (attempt - 1)), 20.0)
        return exp + random.uniform(0, exp * 0.5)
