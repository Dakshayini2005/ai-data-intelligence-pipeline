import pytest
from pydantic import ValidationError

from src.models.schemas import ResearchPaperContent, Source, StartupContent


def test_startup_content_allows_null_optional_fields():
    content = StartupContent(entity_name="Acme AI")
    assert content.employee_count is None
    assert content.total_funding_usd is None
    assert content.industry_tags == []


def test_startup_content_requires_entity_name():
    with pytest.raises(ValidationError):
        StartupContent()


def test_research_paper_requires_title_and_url():
    with pytest.raises(ValidationError):
        ResearchPaperContent(title="Only a title")  # missing paper_url


def test_research_paper_github_fields_default_to_none_not_fabricated():
    content = ResearchPaperContent(title="A Paper", paper_url="https://arxiv.org/abs/1234.5678")
    assert content.github_url is None
    assert content.github_stars is None


def test_source_content_hash_is_deterministic():
    h1 = Source.hash_content("hello world")
    h2 = Source.hash_content("hello world")
    h3 = Source.hash_content("different")
    assert h1 == h2
    assert h1 != h3


def test_source_requires_name_and_url():
    with pytest.raises(ValidationError):
        Source(url="https://example.com")  # missing name
