"""Google Gemini (Flash) provider."""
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

_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-1.5-flash", timeout: float = 60.0):
        if not api_key:
            raise ValueError("Gemini API key is required")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def complete(self, prompt: str, *, system: str | None = None) -> LLMResponse:
        url = f"{_API_BASE}/{self.model}:generateContent?key={self.api_key}"
        contents = [{"role": "user", "parts": [{"text": prompt}]}]
        body: dict = {"contents": contents, "generationConfig": {"responseMimeType": "application/json"}}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                resp = await client.post(url, json=body)
            except httpx.TimeoutException as exc:
                raise ProviderUnavailableError(f"Gemini timeout: {exc}") from exc
            except httpx.RequestError as exc:
                raise ProviderUnavailableError(f"Gemini network error: {exc}") from exc

        if resp.status_code == 429:
            retry_after = resp.headers.get("Retry-After")
            raise RateLimitError(retry_after=float(retry_after) if retry_after else None)
        if resp.status_code == 413:
            raise PayloadTooLargeError("Gemini rejected payload as too large")
        if resp.status_code >= 500:
            raise ProviderUnavailableError(f"Gemini server error {resp.status_code}")
        if resp.status_code >= 400:
            raise ProviderUnavailableError(f"Gemini client error {resp.status_code}: {resp.text[:300]}")

        try:
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, ValueError) as exc:
            raise InvalidResponseError(f"Unexpected Gemini response shape: {exc}") from exc

        return LLMResponse(text=text, provider=self.name, model=self.model, raw=data)
