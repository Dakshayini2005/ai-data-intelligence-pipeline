"""
Central configuration.

All secrets and tunables come from environment variables (see .env.example).
Never hardcode credentials here.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


def _bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    val = os.getenv(name)
    return int(val) if val else default


def _float(name: str, default: float) -> float:
    val = os.getenv(name)
    return float(val) if val else default


@dataclass(frozen=True)
class LLMConfig:
    gemini_api_key: str | None = field(default_factory=lambda: os.getenv("GEMINI_API_KEY"))
    groq_api_key: str | None = field(default_factory=lambda: os.getenv("GROQ_API_KEY"))
    deepseek_api_key: str | None = field(default_factory=lambda: os.getenv("DEEPSEEK_API_KEY"))

    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-1.5-flash"))
    groq_model: str = field(default_factory=lambda: os.getenv("GROQ_MODEL", "llama-3.1-70b-versatile"))
    deepseek_model: str = field(default_factory=lambda: os.getenv("DEEPSEEK_MODEL", "deepseek-chat"))

    max_retries: int = field(default_factory=lambda: _int("LLM_MAX_RETRIES", 4))
    base_backoff_seconds: float = field(default_factory=lambda: _float("LLM_BASE_BACKOFF", 1.0))
    max_backoff_seconds: float = field(default_factory=lambda: _float("LLM_MAX_BACKOFF", 30.0))
    request_timeout_seconds: float = field(default_factory=lambda: _float("LLM_TIMEOUT", 60.0))

    # Rough char budget before we chunk a payload (heuristic ~4 chars/token).
    max_input_chars: int = field(default_factory=lambda: _int("LLM_MAX_INPUT_CHARS", 24000))


@dataclass(frozen=True)
class CrawlerConfig:
    global_concurrency: int = field(default_factory=lambda: _int("CRAWL_GLOBAL_CONCURRENCY", 50))
    per_domain_concurrency: int = field(default_factory=lambda: _int("CRAWL_PER_DOMAIN_CONCURRENCY", 5))
    request_timeout_seconds: float = field(default_factory=lambda: _float("CRAWL_TIMEOUT", 20.0))
    max_retries: int = field(default_factory=lambda: _int("CRAWL_MAX_RETRIES", 3))
    base_backoff_seconds: float = field(default_factory=lambda: _float("CRAWL_BASE_BACKOFF", 1.0))
    user_agent: str = field(
        default_factory=lambda: os.getenv(
            "CRAWL_USER_AGENT",
            "AIDataIntelBot/1.0 (+contact: engineering@example.com)",
        )
    )
    freshness_window_hours: int = field(default_factory=lambda: _int("FRESHNESS_WINDOW_HOURS", 24))


@dataclass(frozen=True)
class DatabaseConfig:
    url: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", "sqlite+aiosqlite:///./data/processed/pipeline.db"
        )
    )
    echo: bool = field(default_factory=lambda: _bool("DATABASE_ECHO", False))


@dataclass(frozen=True)
class RedisConfig:
    url: str = field(default_factory=lambda: os.getenv("REDIS_URL", "redis://localhost:6379/0"))
    enabled: bool = field(default_factory=lambda: _bool("REDIS_ENABLED", False))


@dataclass(frozen=True)
class SheetsConfig:
    spreadsheet_id: str | None = field(default_factory=lambda: os.getenv("GOOGLE_SHEETS_SPREADSHEET_ID"))
    service_account_json_path: str | None = field(
        default_factory=lambda: os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
    )
    batch_size: int = field(default_factory=lambda: _int("SHEETS_BATCH_SIZE", 500))


@dataclass(frozen=True)
class GitHubConfig:
    token: str | None = field(default_factory=lambda: os.getenv("GITHUB_TOKEN"))
    api_base: str = "https://api.github.com"


@dataclass(frozen=True)
class Settings:
    env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))
    llm: LLMConfig = field(default_factory=LLMConfig)
    crawler: CrawlerConfig = field(default_factory=CrawlerConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    redis: RedisConfig = field(default_factory=RedisConfig)
    sheets: SheetsConfig = field(default_factory=SheetsConfig)
    github: GitHubConfig = field(default_factory=GitHubConfig)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
