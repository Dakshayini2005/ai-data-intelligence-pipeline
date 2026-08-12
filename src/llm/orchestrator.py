"""
LLM orchestrator.

Receives extracted content + a target Pydantic schema, and returns a
validated instance of that schema - or raises if every provider/retry
is exhausted. Implements the full fallback chain described in the
assessment: Gemini -> Groq -> DeepSeek, with per-provider exponential
backoff + jitter on 429, and automatic payload shrinking on 413.

Providers that get rate-limited to exhaustion (or come back permanently
unavailable, e.g. auth/billing failure) are put on a cooldown and skipped
on subsequent documents until the cooldown expires - so a dead provider
doesn't waste a full retry cycle on every single document in the batch.

When ALL providers are on cooldown simultaneously, the orchestrator waits
for the soonest one to recover instead of instantly failing the whole batch.
"""
from __future__ import annotations

import asyncio
import json
import random
import time
import structlog
from typing import Type, TypeVar

from pydantic import BaseModel, ValidationError

from .base import (
    InvalidResponseError,
    LLMProvider,
    PayloadTooLargeError,
    ProviderUnavailableError,
    RateLimitError,
)
from .chunking import ContentSections, build_prioritized_payload, estimate_tokens

log = structlog.get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

EXTRACTION_SYSTEM_PROMPT = """\
You are a strict data-extraction engine. You will be given raw web content
and a target JSON schema description. Extract ONLY facts explicitly present
in the content.

Rules:
- Return valid JSON only. No markdown fences, no commentary.
- If a field's value is not clearly present in the content, set it to null.
  NEVER guess, infer beyond the text, or fabricate a plausible-sounding value.
- Do not invent entities, dates, numbers, or URLs that are not in the content.
- Preserve exact spellings of names/URLs as they appear in the source.
"""


class ExtractionFailedError(Exception):
    """Raised when all providers/retries are exhausted or output never validates."""


class LLMOrchestrator:
    def __init__(
        self,
        providers: list[LLMProvider],
        *,
        max_retries_per_provider: int = 4,
        base_backoff_seconds: float = 1.0,
        max_backoff_seconds: float = 30.0,
        max_input_chars: int = 24000,
        provider_cooldown_seconds: float = 45.0,
    ) -> None:
        if not providers:
            raise ValueError("At least one LLM provider is required")
        self.providers = providers
        self.max_retries_per_provider = max_retries_per_provider
        self.base_backoff_seconds = base_backoff_seconds
        self.max_backoff_seconds = max_backoff_seconds
        self.max_input_chars = max_input_chars
        self.provider_cooldown_seconds = provider_cooldown_seconds
        self._dead_until: dict[str, float] = {}

    def _mark_dead(self, provider_name: str, cooldown: float | None = None) -> None:
        self._dead_until[provider_name] = time.time() + (
            cooldown if cooldown is not None else self.provider_cooldown_seconds
        )

    def _is_dead(self, provider_name: str) -> bool:
        until = self._dead_until.get(provider_name)
        return until is not None and time.time() < until

    async def _wait_for_any_provider(self) -> None:
        """If every provider is on cooldown, sleep until the soonest one recovers."""
        now = time.time()
        remaining = [
            self._dead_until[p.name] - now
            for p in self.providers
            if self._is_dead(p.name)
        ]
        if remaining and len(remaining) == len(self.providers):
            wait = max(0.0, min(remaining)) + 0.5
            log.warning(
                "llm_all_providers_on_cooldown_waiting",
                wait_seconds=round(wait, 1),
            )
            await asyncio.sleep(wait)

    async def extract(
        self,
        *,
        sections: ContentSections,
        schema: Type[T],
        source_url: str,
    ) -> tuple[T, str, str]:
        """
        Returns (validated_instance, provider_name, model_name).
        Raises ExtractionFailedError if no provider could produce valid output.
        """
        max_chars = self.max_input_chars
        last_error: Exception | None = None
        any_provider_tried = False

        # If every provider is on cooldown, wait for the soonest to recover
        # instead of instantly failing the whole document.
        await self._wait_for_any_provider()

        for provider in self.providers:
            if self._is_dead(provider.name):
                log.info(
                    "llm_provider_skipped_cooldown",
                    provider=provider.name,
                    source_url=source_url,
                )
                continue

            any_provider_tried = True
            payload = build_prioritized_payload(sections, max_chars=max_chars)
            prompt = self._build_prompt(payload, schema, source_url)

            for attempt in range(1, self.max_retries_per_provider + 1):
                try:
                    response = await provider.complete(
                        prompt, system=EXTRACTION_SYSTEM_PROMPT
                    )
                    validated = self._validate(response.text, schema)
                    log.info(
                        "llm_extraction_succeeded",
                        provider=provider.name,
                        model=provider.model,
                        attempt=attempt,
                        source_url=source_url,
                    )
                    return validated, provider.name, provider.model

                except RateLimitError as exc:
                    last_error = exc
                    if attempt == self.max_retries_per_provider:
                        # Exhausted retries — circuit-break this provider.
                        self._mark_dead(provider.name)
                        break
                    delay = self._compute_backoff(attempt, retry_after=exc.retry_after)
                    log.warning(
                        "llm_rate_limited",
                        provider=provider.name,
                        attempt=attempt,
                        delay_seconds=round(delay, 2),
                        source_url=source_url,
                    )
                    await asyncio.sleep(delay)
                    continue

                except PayloadTooLargeError as exc:
                    # Shrink and retry immediately — no backoff needed.
                    max_chars = max(1000, int(max_chars * 0.6))
                    payload = build_prioritized_payload(sections, max_chars=max_chars)
                    prompt = self._build_prompt(payload, schema, source_url)
                    log.warning(
                        "llm_payload_too_large_shrinking",
                        provider=provider.name,
                        new_max_chars=max_chars,
                        source_url=source_url,
                    )
                    last_error = exc
                    continue

                except InvalidResponseError as exc:
                    log.warning(
                        "llm_invalid_response",
                        provider=provider.name,
                        attempt=attempt,
                        error=str(exc),
                        source_url=source_url,
                    )
                    last_error = exc
                    await asyncio.sleep(self._compute_backoff(attempt))
                    continue

                except ProviderUnavailableError as exc:
                    # Non-retryable (auth, billing, network). Circuit-break immediately.
                    self._mark_dead(provider.name)
                    log.error(
                        "llm_provider_unavailable",
                        provider=provider.name,
                        error=str(exc),
                        source_url=source_url,
                    )
                    last_error = exc
                    break

            log.warning(
                "llm_provider_exhausted_falling_back",
                provider=provider.name,
                source_url=source_url,
            )

        if not any_provider_tried:
            log.error("llm_all_providers_on_cooldown", source_url=source_url)

        raise ExtractionFailedError(
            f"All LLM providers exhausted for {source_url}. Last error: {last_error}"
        )

    def _compute_backoff(
        self, attempt: int, *, retry_after: float | None = None
    ) -> float:
        if retry_after is not None:
            return min(retry_after, self.max_backoff_seconds)
        exp = min(
            self.base_backoff_seconds * (2 ** (attempt - 1)), self.max_backoff_seconds
        )
        jitter = random.uniform(0, exp * 0.5)
        return exp + jitter

    def _validate(self, raw_text: str, schema: Type[T]) -> T:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            cleaned = cleaned.split("\n", 1)[-1] if "\n" in cleaned else cleaned
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise InvalidResponseError(
                f"Response was not valid JSON: {exc}"
            ) from exc
        try:
            return schema.model_validate(data)
        except ValidationError as exc:
            raise InvalidResponseError(
                f"Response failed schema validation: {exc}"
            ) from exc

    def _build_prompt(self, payload: str, schema: Type[T], source_url: str) -> str:
        schema_json = json.dumps(schema.model_json_schema(), indent=2)
        return (
            f"SOURCE URL: {source_url}\n\n"
            f"TARGET JSON SCHEMA:\n{schema_json}\n\n"
            f"CONTENT TO EXTRACT FROM:\n{payload}\n\n"
            "Return a single JSON object matching the schema exactly."
        )
