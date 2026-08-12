"""Base provider interface and error taxonomy for the LLM orchestration layer."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class LLMError(Exception):
    """Base class for all LLM-provider errors."""


class RateLimitError(LLMError):
    """HTTP 429 - too many requests. Caller should back off and retry."""

    def __init__(self, retry_after: float | None = None):
        self.retry_after = retry_after
        super().__init__(f"Rate limited (retry_after={retry_after})")


class PayloadTooLargeError(LLMError):
    """HTTP 413 - request payload / context window exceeded."""


class ProviderUnavailableError(LLMError):
    """Non-retryable provider failure (5xx exhausted, auth failure, network down)."""


class InvalidResponseError(LLMError):
    """Provider responded but output failed JSON/schema validation."""


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    raw: dict | None = None


class LLMProvider(ABC):
    name: str
    model: str

    @abstractmethod
    async def complete(self, prompt: str, *, system: str | None = None) -> LLMResponse:
        """
        Issue a single completion request.

        Must raise RateLimitError on HTTP 429, PayloadTooLargeError on HTTP 413,
        and ProviderUnavailableError for anything else non-retryable. Implementations
        should NOT swallow these - the orchestrator relies on them for control flow.
        """
        raise NotImplementedError
