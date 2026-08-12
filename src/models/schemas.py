"""
Canonical structured schemas.

Every record produced by the pipeline conforms to one of these models.
Fields that cannot be verified from a source MUST be null - never fabricated.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

SCHEMA_VERSION = "1.0.0"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RecordType(str, Enum):
    STARTUP = "STARTUP"
    PRODUCT = "PRODUCT"
    RESEARCH_PAPER = "RESEARCH_PAPER"
    JOB = "JOB"
    NEWS = "NEWS"


class ExtractionMethod(str, Enum):
    SOURCE_DERIVED = "source_derived"   # scraped/parsed directly, high trust
    MODEL_INFERRED = "model_inferred"   # LLM interpreted free text, lower trust
    HYBRID = "hybrid"


class Source(BaseModel):
    """Provenance block required on every record."""

    model_config = ConfigDict(frozen=True)

    name: str
    url: str
    collected_at: datetime = Field(default_factory=utcnow)
    http_status: Optional[int] = None
    content_hash: Optional[str] = None
    parser_version: Optional[str] = None
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    extraction_confidence: Optional[float] = None
    extraction_method: ExtractionMethod = ExtractionMethod.SOURCE_DERIVED
    error_status: Optional[str] = None

    @staticmethod
    def hash_content(raw: str) -> str:
        return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()


class BaseRecord(BaseModel):
    schema_version: str = SCHEMA_VERSION
    record_type: RecordType
    source: Source
    dedup_key: Optional[str] = None  # populated by the dedup stage, not the extractor


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------
class StartupContent(BaseModel):
    entity_name: str
    canonical_entity_name: Optional[str] = None
    description: Optional[str] = None
    website: Optional[str] = None
    founded_year: Optional[int] = None
    employee_count: Optional[str] = None  # keep as bucket/string ("11-50") - ranges rarely exact
    headquarters: Optional[str] = None
    industry_tags: list[str] = Field(default_factory=list)
    funding_stage: Optional[str] = None
    total_funding_usd: Optional[float] = None


class StartupRecord(BaseRecord):
    record_type: RecordType = RecordType.STARTUP
    content: StartupContent


# ---------------------------------------------------------------------------
# Product
# ---------------------------------------------------------------------------
class ProductContent(BaseModel):
    product_name: str
    startup_name: Optional[str] = None
    canonical_startup_name: Optional[str] = None
    description: Optional[str] = None
    product_url: Optional[str] = None
    pricing_model: Optional[str] = None  # e.g. "freemium", "subscription", "usage-based"
    category: Optional[str] = None
    launch_date: Optional[datetime] = None


class ProductRecord(BaseRecord):
    record_type: RecordType = RecordType.PRODUCT
    content: ProductContent


# ---------------------------------------------------------------------------
# Research paper
# ---------------------------------------------------------------------------
class ResearchPaperContent(BaseModel):
    title: str
    authors: list[str] = Field(default_factory=list)
    abstract: Optional[str] = None
    paper_url: str
    arxiv_id: Optional[str] = None
    github_url: Optional[str] = None
    github_stars: Optional[int] = None
    published_date: Optional[datetime] = None
    categories: list[str] = Field(default_factory=list)


class ResearchPaperRecord(BaseRecord):
    record_type: RecordType = RecordType.RESEARCH_PAPER
    content: ResearchPaperContent


# ---------------------------------------------------------------------------
# Job
# ---------------------------------------------------------------------------
class JobContent(BaseModel):
    title: str
    company: str
    canonical_company: Optional[str] = None
    date: Optional[datetime] = None
    location: Optional[str] = None
    is_remote: Optional[bool] = None
    role_family: Optional[str] = None  # e.g. "ML Engineer", "Data Scientist"
    job_url: str
    salary_range: Optional[str] = None


class JobRecord(BaseRecord):
    record_type: RecordType = RecordType.JOB
    content: JobContent


# ---------------------------------------------------------------------------
# News
# ---------------------------------------------------------------------------
class NewsContent(BaseModel):
    headline: str
    summary: Optional[str] = None
    body_text: Optional[str] = None
    article_url: str
    published_at: Optional[datetime] = None
    author: Optional[str] = None
    entities_mentioned: list[str] = Field(default_factory=list)


class NewsRecord(BaseRecord):
    record_type: RecordType = RecordType.NEWS
    content: NewsContent


# ---------------------------------------------------------------------------
# Entity resolution
# ---------------------------------------------------------------------------
class ResolutionMethod(str, Enum):
    NORMALIZATION = "normalization"
    ALIAS_MATCH = "alias_match"
    EXACT_MATCH = "exact_match"
    FUZZY_MATCH = "fuzzy_match"
    LLM_ASSISTED = "llm_assisted"
    NO_MATCH = "no_match"


class EntityMapping(BaseModel):
    raw_name: str
    canonical_name: str
    method: ResolutionMethod
    confidence: float = Field(ge=0.0, le=1.0)
    resolved_at: datetime = Field(default_factory=utcnow)
