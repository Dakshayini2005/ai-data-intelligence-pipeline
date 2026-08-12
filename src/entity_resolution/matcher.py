"""Fuzzy matching against a canonical entity registry."""
from __future__ import annotations

from dataclasses import dataclass

from rapidfuzz import fuzz, process

from .normalizer import normalize_entity_name


@dataclass(frozen=True)
class FuzzyMatch:
    canonical_name: str
    score: float  # 0-100 rapidfuzz score


def best_fuzzy_match(
    normalized_query: str,
    normalized_candidates: dict[str, str],  # normalized_key -> canonical_name
    *,
    score_threshold: float = 90.0,
) -> FuzzyMatch | None:
    """
    Find the best fuzzy match above `score_threshold`.
    `normalized_candidates` maps a normalized key to its canonical display name.
    """
    if not normalized_query or not normalized_candidates:
        return None

    result = process.extractOne(
        normalized_query,
        list(normalized_candidates.keys()),
        scorer=fuzz.WRatio,
        score_cutoff=score_threshold,
    )
    if result is None:
        return None
    matched_key, score, _ = result
    return FuzzyMatch(canonical_name=normalized_candidates[matched_key], score=score)
