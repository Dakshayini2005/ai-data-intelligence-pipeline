"""
Date / freshness engine.

Responsible for turning messy, source-specific date strings into
timezone-aware UTC datetimes, and for deciding whether a News/Job
record falls inside the freshness window.

Design:
  1. Try structured metadata first (JSON-LD, OpenGraph) - most reliable.
  2. Try absolute date parsing (dateutil, with dayfirst disambiguation).
  3. Try relative date parsing ("2 hours ago", "yesterday").
  4. If nothing works, return None - callers must NOT assume freshness
     for an unverifiable date. Silently marking unverifiable content as
     "fresh" is a data-integrity violation.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from dateutil import parser as dateutil_parser

_RELATIVE_PATTERN = re.compile(
    r"(?P<num>\d+)\s*(?P<unit>second|minute|min|hour|hr|day|week|month|year)s?\s+ago",
    re.IGNORECASE,
)

_UNIT_TO_KWARGS = {
    "second": "seconds",
    "minute": "minutes",
    "min": "minutes",
    "hour": "hours",
    "hr": "hours",
    "day": "days",
    "week": "weeks",
}

_SPECIAL_RELATIVE = {
    "just now": timedelta(seconds=0),
    "moments ago": timedelta(seconds=30),
    "today": timedelta(hours=0),
    "yesterday": timedelta(days=1),
}


def parse_relative_date(text: str, *, now: Optional[datetime] = None) -> Optional[datetime]:
    """Parse strings like '2 hours ago', '30 minutes ago', 'yesterday'."""
    if not text:
        return None
    now = now or datetime.now(timezone.utc)
    normalized = text.strip().lower()

    if normalized in _SPECIAL_RELATIVE:
        return now - _SPECIAL_RELATIVE[normalized]

    match = _RELATIVE_PATTERN.search(normalized)
    if not match:
        # months/years need special handling since timedelta has no month unit
        month_match = re.search(r"(?P<num>\d+)\s*month", normalized)
        if month_match:
            months = int(month_match.group("num"))
            return now - timedelta(days=30 * months)
        year_match = re.search(r"(?P<num>\d+)\s*year", normalized)
        if year_match:
            years = int(year_match.group("num"))
            return now - timedelta(days=365 * years)
        return None

    num = int(match.group("num"))
    unit = match.group("unit").lower()
    kwarg = _UNIT_TO_KWARGS.get(unit)
    if not kwarg:
        return None
    return now - timedelta(**{kwarg: num})


def parse_absolute_date(text: str) -> Optional[datetime]:
    """Parse absolute date strings such as '2026-08-09' or 'August 9, 2026'."""
    if not text:
        return None
    try:
        dt = dateutil_parser.parse(text.strip(), fuzzy=True)
    except (ValueError, OverflowError):
        return None
    return _ensure_utc(dt)


def extract_date_from_jsonld(html: str) -> Optional[datetime]:
    """Look for datePublished/dateCreated in embedded JSON-LD blocks."""
    for match in re.finditer(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html,
        re.DOTALL | re.IGNORECASE,
    ):
        raw = match.group(1).strip()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            for key in ("datePublished", "dateCreated", "uploadDate"):
                if key in candidate:
                    parsed = parse_absolute_date(str(candidate[key]))
                    if parsed:
                        return parsed
    return None


def extract_date_from_opengraph(html: str) -> Optional[datetime]:
    match = re.search(
        r'<meta[^>]+property=["\']article:published_time["\'][^>]+content=["\']([^"\']+)["\']',
        html,
        re.IGNORECASE,
    )
    if not match:
        match = re.search(
            r'<meta[^>]+name=["\']publish-date["\'][^>]+content=["\']([^"\']+)["\']',
            html,
            re.IGNORECASE,
        )
    if match:
        return parse_absolute_date(match.group(1))
    return None


def resolve_publication_date(
    *,
    visible_text: Optional[str] = None,
    html: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Optional[datetime]:
    """
    Best-effort pipeline for finding a publication date, in priority order:
    JSON-LD -> OpenGraph -> visible relative text -> visible absolute text.
    Returns None (never a guess) if nothing is confidently resolvable.
    """
    if html:
        for extractor in (extract_date_from_jsonld, extract_date_from_opengraph):
            result = extractor(html)
            if result:
                return result

    if visible_text:
        relative = parse_relative_date(visible_text, now=now)
        if relative:
            return relative
        absolute = parse_absolute_date(visible_text)
        if absolute:
            return absolute

    return None


def is_fresh(published_at: Optional[datetime], *, window_hours: int = 24, now: Optional[datetime] = None) -> bool:
    """
    Freshness gate. An unverifiable (None) publication date is REJECTED,
    not assumed fresh - this is a deliberate data-integrity choice.
    """
    if published_at is None:
        return False
    now = now or datetime.now(timezone.utc)
    published_at = _ensure_utc(published_at)
    return (now - published_at) <= timedelta(hours=window_hours)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)
