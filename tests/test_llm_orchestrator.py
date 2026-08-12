import json

import pytest
from pydantic import BaseModel

from src.llm.base import LLMResponse, PayloadTooLargeError, ProviderUnavailableError, RateLimitError
from src.llm.chunking import ContentSections
from src.llm.orchestrator import ExtractionFailedError, LLMOrchestrator


class DummySchema(BaseModel):
    name: str
    value: int | None = None


class ScriptedProvider:
    """A fake LLMProvider that plays back a scripted sequence of responses/errors."""

    def __init__(self, name: str, script: list):
        self.name = name
        self.model = f"{name}-model"
        self._script = list(script)
        self.calls = 0

    async def complete(self, prompt: str, *, system: str | None = None):
        self.calls += 1
        if not self._script:
            raise ProviderUnavailableError("script exhausted")
        step = self._script.pop(0)
        if isinstance(step, Exception):
            raise step
        return LLMResponse(text=step, provider=self.name, model=self.model)


@pytest.mark.asyncio
async def test_succeeds_on_first_try():
    provider = ScriptedProvider("p1", [json.dumps({"name": "ok", "value": 1})])
    orch = LLMOrchestrator([provider], base_backoff_seconds=0.01, max_backoff_seconds=0.02)
    result, provider_name, model = await orch.extract(
        sections=ContentSections(title="t", main_content="c"), schema=DummySchema, source_url="https://x"
    )
    assert result.name == "ok"
    assert provider_name == "p1"


@pytest.mark.asyncio
async def test_retries_after_rate_limit_then_succeeds():
    provider = ScriptedProvider(
        "p1", [RateLimitError(retry_after=0.01), json.dumps({"name": "ok"})]
    )
    orch = LLMOrchestrator([provider], base_backoff_seconds=0.01, max_backoff_seconds=0.02)
    result, _, _ = await orch.extract(
        sections=ContentSections(title="t", main_content="c"), schema=DummySchema, source_url="https://x"
    )
    assert result.name == "ok"
    assert provider.calls == 2


@pytest.mark.asyncio
async def test_shrinks_payload_on_413_then_succeeds():
    provider = ScriptedProvider(
        "p1", [PayloadTooLargeError("too big"), json.dumps({"name": "ok"})]
    )
    orch = LLMOrchestrator([provider], max_input_chars=1000, base_backoff_seconds=0.01)
    big_sections = ContentSections(title="t", main_content="x" * 5000)
    result, _, _ = await orch.extract(sections=big_sections, schema=DummySchema, source_url="https://x")
    assert result.name == "ok"
    assert provider.calls == 2


@pytest.mark.asyncio
async def test_falls_back_to_next_provider_when_first_unavailable():
    p1 = ScriptedProvider("p1", [ProviderUnavailableError("down")])
    p2 = ScriptedProvider("p2", [json.dumps({"name": "from-p2"})])
    orch = LLMOrchestrator([p1, p2], base_backoff_seconds=0.01)
    result, provider_name, _ = await orch.extract(
        sections=ContentSections(title="t", main_content="c"), schema=DummySchema, source_url="https://x"
    )
    assert provider_name == "p2"
    assert result.name == "from-p2"


@pytest.mark.asyncio
async def test_invalid_json_is_never_silently_accepted():
    provider = ScriptedProvider("p1", ["not valid json {{{", "still not json"])
    orch = LLMOrchestrator([provider], max_retries_per_provider=2, base_backoff_seconds=0.01)
    with pytest.raises(ExtractionFailedError):
        await orch.extract(
            sections=ContentSections(title="t", main_content="c"), schema=DummySchema, source_url="https://x"
        )


@pytest.mark.asyncio
async def test_all_providers_exhausted_raises():
    p1 = ScriptedProvider("p1", [ProviderUnavailableError("down")])
    p2 = ScriptedProvider("p2", [ProviderUnavailableError("also down")])
    orch = LLMOrchestrator([p1, p2], base_backoff_seconds=0.01)
    with pytest.raises(ExtractionFailedError):
        await orch.extract(
            sections=ContentSections(title="t", main_content="c"), schema=DummySchema, source_url="https://x"
        )
