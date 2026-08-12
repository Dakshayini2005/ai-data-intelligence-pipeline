import pytest

from src.entity_resolution.normalizer import normalize_entity_name
from src.entity_resolution.resolver import EntityResolver
from src.models.schemas import ResolutionMethod


def test_normalize_strips_suffix_and_punctuation():
    assert normalize_entity_name("OpenAI, Inc.") == "openai"
    assert normalize_entity_name("Open AI") == "open ai"


@pytest.mark.asyncio
async def test_alias_match():
    resolver = EntityResolver(seed_entities=["OpenAI"], aliases={"Open AI": "OpenAI"})
    mapping = await resolver.resolve("Open AI")
    assert mapping.canonical_name == "OpenAI"
    assert mapping.method == ResolutionMethod.ALIAS_MATCH
    assert mapping.confidence == 1.0


@pytest.mark.asyncio
async def test_exact_match_after_normalization():
    resolver = EntityResolver(seed_entities=["OpenAI"])
    mapping = await resolver.resolve("OpenAI, Inc.")
    assert mapping.canonical_name == "OpenAI"
    assert mapping.method == ResolutionMethod.EXACT_MATCH


@pytest.mark.asyncio
async def test_fuzzy_match_typo():
    resolver = EntityResolver(seed_entities=["Anthropic"], fuzzy_threshold=85.0)
    mapping = await resolver.resolve("Anthorpic")
    assert mapping.canonical_name == "Anthropic"
    assert mapping.method == ResolutionMethod.FUZZY_MATCH
    assert 0.0 < mapping.confidence <= 1.0


@pytest.mark.asyncio
async def test_no_match_registers_new_entity_rather_than_forcing():
    resolver = EntityResolver(seed_entities=["OpenAI"])
    mapping = await resolver.resolve("UnknownCompanyX")
    assert mapping.canonical_name == "UnknownCompanyX"
    assert mapping.method == ResolutionMethod.NO_MATCH


@pytest.mark.asyncio
async def test_mapping_log_records_every_resolution():
    resolver = EntityResolver(seed_entities=["OpenAI"])
    await resolver.resolve("OpenAI")
    await resolver.resolve("Some New Co")
    assert len(resolver.mapping_log) == 2


@pytest.mark.asyncio
async def test_llm_assisted_only_used_when_deterministic_fails():
    calls = []

    async def fake_llm_resolver(raw_name, candidates):
        calls.append(raw_name)
        return "Anthropic" if "anthropic" in raw_name.lower() else None

    resolver = EntityResolver(seed_entities=["Anthropic"], llm_resolver=fake_llm_resolver, fuzzy_threshold=99.0)
    mapping = await resolver.resolve("The Anthropic Company (formerly Claude Labs)")
    assert mapping.method == ResolutionMethod.LLM_ASSISTED
    assert mapping.canonical_name == "Anthropic"
    assert len(calls) == 1

    # An exact match should NOT call the LLM at all.
    await resolver.resolve("Anthropic")
    assert len(calls) == 1
