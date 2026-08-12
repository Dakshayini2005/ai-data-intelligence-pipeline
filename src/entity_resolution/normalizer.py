"""Text normalization utilities used by the entity resolver."""
from __future__ import annotations

import re
import unicodedata

_SUFFIXES = [
    r"\binc\.?\b", r"\bincorporated\b", r"\bllc\.?\b", r"\bltd\.?\b",
    r"\blimited\b", r"\bcorp\.?\b", r"\bcorporation\b", r"\bco\.?\b",
    r"\bplc\.?\b", r"\bgmbh\b", r"\bs\.?a\.?\b", r"\bpbc\b",
]
_SUFFIX_PATTERN = re.compile("|".join(_SUFFIXES), re.IGNORECASE)
_PUNCT_PATTERN = re.compile(r"[^\w\s]")
_WHITESPACE_PATTERN = re.compile(r"\s+")


def unicode_normalize(text: str) -> str:
    """LEVEL 1: Unicode NFKC normalization (handles accents, full-width chars, etc.)."""
    return unicodedata.normalize("NFKC", text or "")


def lowercase_normalize(text: str) -> str:
    """LEVEL 2."""
    return text.lower()


def strip_punctuation_and_whitespace(text: str) -> str:
    """LEVEL 3."""
    text = _PUNCT_PATTERN.sub(" ", text)
    text = _WHITESPACE_PATTERN.sub(" ", text).strip()
    return text


def strip_corporate_suffix(text: str) -> str:
    text = _SUFFIX_PATTERN.sub("", text)
    return _WHITESPACE_PATTERN.sub(" ", text).strip()


def normalize_entity_name(raw: str) -> str:
    """
    Full normalization pipeline (levels 1-3 + suffix stripping) used as the
    matching key. This is NOT the display name - it's a canonicalization key.
    """
    if not raw:
        return ""
    text = unicode_normalize(raw)
    text = lowercase_normalize(text)
    text = strip_corporate_suffix(text)
    text = strip_punctuation_and_whitespace(text)
    return text
