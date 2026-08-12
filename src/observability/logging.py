"""Structured logging + lightweight run metrics."""
from __future__ import annotations

import logging
import sys
from dataclasses import asdict, dataclass, field

import structlog


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=getattr(logging, level.upper(), logging.INFO))
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(getattr(logging, level.upper(), logging.INFO)),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


@dataclass
class RunMetrics:
    pages_discovered: int = 0
    pages_fetched: int = 0
    http_failures: int = 0
    retries: int = 0
    llm_calls: int = 0
    llm_failures: int = 0
    records_extracted: int = 0
    records_rejected: int = 0
    duplicates: int = 0
    freshness_failures: int = 0
    entity_matches: int = 0
    per_source: dict[str, dict[str, int]] = field(default_factory=dict)

    def bump(self, source: str, field_name: str, amount: int = 1) -> None:
        setattr(self, field_name, getattr(self, field_name) + amount)
        bucket = self.per_source.setdefault(source, {})
        bucket[field_name] = bucket.get(field_name, 0) + amount

    def as_dict(self) -> dict:
        return asdict(self)
