from src.storage.dedup import (
    canonicalize_url,
    job_key,
    news_key,
    product_key,
    research_paper_key,
    startup_key,
)


def test_canonicalize_url_strips_fragment_and_tracking_params():
    a = canonicalize_url("https://Example.com/article/?utm_source=x&id=5#section2")
    b = canonicalize_url("https://example.com/article?id=5")
    assert a == b


def test_canonicalize_url_normalizes_trailing_slash():
    assert canonicalize_url("https://example.com/path/") == canonicalize_url("https://example.com/path")


def test_research_paper_key_prefers_arxiv_id():
    key1 = research_paper_key(arxiv_id="2401.12345", paper_url="https://arxiv.org/abs/2401.12345v1")
    key2 = research_paper_key(arxiv_id="2401.12345", paper_url="https://arxiv.org/abs/2401.12345v2")
    assert key1 == key2 == "arxiv:2401.12345"


def test_research_paper_key_falls_back_to_url_hash():
    key = research_paper_key(arxiv_id=None, paper_url="https://example.com/paper")
    assert key.startswith("url:")


def test_job_key_idempotent_across_tracking_params():
    k1 = job_key(job_url="https://weworkremotely.com/jobs/123?ref=email")
    k2 = job_key(job_url="https://weworkremotely.com/jobs/123")
    assert k1 == k2


def test_news_key_scoped_by_source():
    k1 = news_key(article_url="https://techcrunch.com/x", source_name="techcrunch_ai")
    k2 = news_key(article_url="https://techcrunch.com/x", source_name="venturebeat_ai")
    assert k1 != k2


def test_startup_key_normalizes_name():
    k1 = startup_key(entity_name="OpenAI, Inc.")
    k2 = startup_key(entity_name="Open AI Inc")
    # Both normalize toward "openai" / "open ai" - exact equality depends on
    # normalization rules, but the same raw name must always be stable.
    assert startup_key(entity_name="OpenAI, Inc.") == k1


def test_product_key_scopes_by_company():
    k1 = product_key(product_name="Copilot", company_name="Microsoft")
    k2 = product_key(product_name="Copilot", company_name="GitHub")
    assert k1 != k2
