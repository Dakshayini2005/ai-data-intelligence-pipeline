"""
Entity resolution engine.

Cascade (stops at first confident match):
  1-3. Unicode / lowercase / punctuation normalization (implicit in every step)
  4. Known alias table lookup
  5. Exact canonical-name match (post normalization)
  6. Fuzzy match against canonical registry
  7. LLM-assisted match (only when deterministic methods fail AND an
     llm_resolver callable is supplied - kept optional so this module has
     zero hard dependency on any LLM provider)

Every resolution is recorded as an EntityMapping (raw_name, canonical_name,
method, confidence) for full auditability - this is what feeds the
"Entity Mapping Log" sheet tab.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Awaitable, Callable, Optional

from src.models.schemas import EntityMapping, ResolutionMethod

from .matcher import best_fuzzy_match
from .normalizer import normalize_entity_name

LLMResolverFn = Callable[[str, list[str]], Awaitable[Optional[str]]]


class EntityResolver:
    def __init__(
        self,
        *,
        seed_entities: Optional[list[str]] = None,
        aliases: Optional[dict[str, str]] = None,
        fuzzy_threshold: float = 90.0,
        llm_resolver: Optional[LLMResolverFn] = None,
    ) -> None:
        # canonical_name registry, keyed by its own normalized form
        self._canonical_by_normalized: dict[str, str] = {}
        # raw alias string (normalized) -> canonical name
        self._alias_by_normalized: dict[str, str] = {}
        self._fuzzy_threshold = fuzzy_threshold
        self._llm_resolver = llm_resolver
        self.mapping_log: list[EntityMapping] = []

        for name in seed_entities or []:
            self.register_canonical(name)
        for alias, canonical in (aliases or {}).items():
            self.register_alias(alias, canonical)

    # -- registry management -------------------------------------------------
    def register_canonical(self, canonical_name: str) -> None:
        key = normalize_entity_name(canonical_name)
        self._canonical_by_normalized[key] = canonical_name

    def register_alias(self, alias: str, canonical_name: str) -> None:
        self.register_canonical(canonical_name)
        self._alias_by_normalized[normalize_entity_name(alias)] = canonical_name

    @classmethod
    def from_seed_file(cls, path: str | Path, **kwargs) -> "EntityResolver":
        data = json.loads(Path(path).read_text())
        return cls(
            seed_entities=data.get("canonical_entities", []),
            aliases=data.get("aliases", {}),
            **kwargs,
        )

    # -- resolution ------------------------------------------------------------
    async def resolve(self, raw_name: str) -> EntityMapping:
        if not raw_name or not raw_name.strip():
            mapping = EntityMapping(
                raw_name=raw_name,
                canonical_name=raw_name,
                method=ResolutionMethod.NO_MATCH,
                confidence=1.0,
            )
            self.mapping_log.append(mapping)
            return mapping

        normalized = normalize_entity_name(raw_name)

        # LEVEL 4: alias table
        if normalized in self._alias_by_normalized:
            return self._record(raw_name, self._alias_by_normalized[normalized], ResolutionMethod.ALIAS_MATCH, 1.0)

        # LEVEL 5: exact canonical match (post-normalization)
        if normalized in self._canonical_by_normalized:
            return self._record(raw_name, self._canonical_by_normalized[normalized], ResolutionMethod.EXACT_MATCH, 1.0)

        # LEVEL 6: fuzzy match
        fuzzy = best_fuzzy_match(
            normalized, self._canonical_by_normalized, score_threshold=self._fuzzy_threshold
        )
        if fuzzy:
            confidence = round(fuzzy.score / 100.0, 4)
            return self._record(raw_name, fuzzy.canonical_name, ResolutionMethod.FUZZY_MATCH, confidence)

        # LEVEL 7: LLM-assisted (optional, only when deterministic methods failed)
        if self._llm_resolver is not None:
            candidates = list(self._canonical_by_normalized.values())
            llm_result = await self._llm_resolver(raw_name, candidates)
            if llm_result:
                return self._record(raw_name, llm_result, ResolutionMethod.LLM_ASSISTED, 0.75)

        # No confident match: register the raw name itself as a new canonical
        # entity rather than forcing it into an unrelated existing one.
        self.register_canonical(raw_name)
        return self._record(raw_name, raw_name, ResolutionMethod.NO_MATCH, 1.0)

    def _record(
        self, raw_name: str, canonical_name: str, method: ResolutionMethod, confidence: float
    ) -> EntityMapping:
        mapping = EntityMapping(
            raw_name=raw_name, canonical_name=canonical_name, method=method, confidence=confidence
        )
        self.mapping_log.append(mapping)
        return mapping
