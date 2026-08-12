from datetime import datetime, timedelta, timezone

from src.extraction.date_parser import (
    is_fresh,
    parse_absolute_date,
    parse_relative_date,
    resolve_publication_date,
)

NOW = datetime(2026, 8, 9, 12, 0, 0, tzinfo=timezone.utc)


def test_parse_relative_hours_ago():
    result = parse_relative_date("2 hours ago", now=NOW)
    assert result == NOW - timedelta(hours=2)


def test_parse_relative_minutes_ago():
    result = parse_relative_date("30 minutes ago", now=NOW)
    assert result == NOW - timedelta(minutes=30)


def test_parse_relative_yesterday():
    result = parse_relative_date("Yesterday", now=NOW)
    assert result == NOW - timedelta(days=1)


def test_parse_relative_unparseable_returns_none():
    assert parse_relative_date("a long time ago in a galaxy far away", now=NOW) is None


def test_parse_absolute_iso_date():
    result = parse_absolute_date("2026-08-09")
    assert result.year == 2026 and result.month == 8 and result.day == 9


def test_parse_absolute_long_form():
    result = parse_absolute_date("August 9, 2026")
    assert result.year == 2026 and result.month == 8 and result.day == 9


def test_parse_absolute_garbage_returns_none():
    assert parse_absolute_date("") is None


def test_resolve_publication_date_prefers_relative_text():
    result = resolve_publication_date(visible_text="3 hours ago", now=NOW)
    assert result == NOW - timedelta(hours=3)


def test_resolve_publication_date_none_when_unverifiable():
    assert resolve_publication_date(visible_text="", html=None) is None


def test_is_fresh_within_window():
    published = NOW - timedelta(hours=5)
    assert is_fresh(published, window_hours=24, now=NOW) is True


def test_is_fresh_outside_window():
    published = NOW - timedelta(hours=30)
    assert is_fresh(published, window_hours=24, now=NOW) is False


def test_is_fresh_none_is_rejected_not_assumed_fresh():
    """Critical data-integrity behavior: unverifiable dates must NOT be treated as fresh."""
    assert is_fresh(None, window_hours=24, now=NOW) is False
