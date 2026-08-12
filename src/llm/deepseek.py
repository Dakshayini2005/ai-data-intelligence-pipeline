"""DeepSeek provider - OpenAI-compatible chat completions API. Third and final fallback tier."""
from __future__ import annotations

import httpx

from .base import (
    InvalidResponseError,
    LLMProvider,
    LLMResponse,
    PayloadTooLargeError,
    ProviderUnavailableError,
    RateLimitError,
)

_API_URL = "https://api.deepseek.com/chat/completions"


class DeepSeekProvider(LLMProvider):
    name = "deepseek"

    def __init__(self, api_key: str, model: str = "deepseek-chat", timeout: float = 60.0):
        if not api_key:
            raise ValueError("DeepSeek API key is required")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def complete(self, prompt: str, *, system: str | None = None) -> LLMResponse:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        body = {
            "model": self.model,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "temperature": 0,
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                resp = await client.post(_API_URL, json=body, headers=headers)
            except httpx.TimeoutException as exc:
                raise ProviderUnavailableError(f"DeepSeek timeout: {exc}") from exc
            except httpx.RequestError as exc:
                raise ProviderUnavailableError(f"DeepSeek network error: {exc}") from exc

        if resp.status_code == 429:
            retry_after = resp.headers.get("Retry-After")
            raise RateLimitError(retry_after=float(retry_after) if retry_after else None)
        if resp.status_code == 413:
            raise PayloadTooLargeError("DeepSeek rejected payload as too large")
        if resp.status_code >= 500:
            raise ProviderUnavailableError(f"DeepSeek server error {resp.status_code}")
        if resp.status_code >= 400:
            raise ProviderUnavailableError(f"DeepSeek client error {resp.status_code}: {resp.text[:300]}")

        try:
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as exc:
            raise InvalidResponseError(f"Unexpected DeepSeek response shape: {exc}") from exc

        return LLMResponse(text=text, provider=self.name, model=self.model, raw=data)
