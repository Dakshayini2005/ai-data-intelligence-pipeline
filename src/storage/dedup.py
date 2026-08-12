"""
Stable dedup-key construction per record type.

Running the pipeline twice must not duplicate rows: each record type gets a
deterministic key built from its most stable identifying field(s), and the
DB layer enforces uniqueness on that key (see database.py UniqueConstraints)
with an upsert-on-conflict write path in repositories.py.
"""
from __future__ import annotations

import hashlib
import re
from urllib.parse import urldefrag, urlparse, urlunparse

from src.entity_resolution.normalizer import normalize_entity_name


def canonicalize_url(url: str) -> str:
    """Strip fragment + tracking-ish query params, normalize trailing slash/scheme."""
    url, _frag = urldefrag(url)
    parsed = urlparse(url)
    # Drop common tracking params.
    if parsed.query:
        kept = [
            kv for kv in parsed.query.split("&")
            if kv.split("=")[0].lower() not in {"utm_source", "utm_medium", "utm_campaign", "ncid", "ref"}
        ]
        query = "&".join(kept)
    else:
        query = ""
    path = parsed.path.rstrip("/") or "/"
    normalized = urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), path, "", query, ""))
    return normalized


def _hash(*parts: str) -> str:
    return hashlib.sha256("||".join(parts).encode("utf-8", errors="ignore")).hexdigest()[:32]


def research_paper_key(*, arxiv_id: str | None, paper_url: str) -> str:
    if arxiv_id:
        return f"arxiv:{arxiv_id}"
    return f"url:{_hash(canonicalize_url(paper_url))}"


def news_key(*, article_url: str, source_name: str) -> str:
    return f"news:{source_name}:{_hash(canonicalize_url(article_url))}"


def job_key(*, job_url: str) -> str:
    return f"job:{_hash(canonicalize_url(job_url))}"


def startup_key(*, entity_name: str, domain: str | None = None) -> str:
    base = normalize_entity_name(entity_name)
    if domain:
        return f"startup:{base}:{domain.lower()}"
    return f"startup:{base}"


def product_key(*, product_name: str, company_name: str | None) -> str:
    base = normalize_entity_name(product_name)
    company = normalize_entity_name(company_name) if company_name else ""
    return f"product:{base}:{company}"
