"""
Intelligent chunking.

Instead of blindly truncating a raw string at N characters, we prioritize
semantically valuable sections in this order: title -> headings -> main
content -> metadata -> tables -> remaining text. This maximizes the chance
that extraction has enough context even when the payload must be cut down
to satisfy an LLM provider's context window (or after a 413 response).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ContentSections:
    title: str = ""
    headings: list[str] = field(default_factory=list)
    main_content: str = ""
    metadata: str = ""
    tables: list[str] = field(default_factory=list)
    remaining_text: str = ""


PRIORITY_ORDER = ["title", "headings", "main_content", "metadata", "tables", "remaining_text"]


def build_prioritized_payload(sections: ContentSections, *, max_chars: int) -> str:
    """
    Greedily assemble a payload under `max_chars`, respecting section priority.
    Always includes the title in full (truncated only as an absolute last resort).
    """
    parts: list[str] = []
    budget = max_chars

    def take(label: str, text: str) -> None:
        nonlocal budget
        if not text or budget <= 0:
            return
        block = f"## {label}\n{text.strip()}\n"
        if len(block) > budget:
            block = block[: max(0, budget - 20)] + "\n...[truncated]\n"
        parts.append(block)
        budget -= len(block)

    take("TITLE", sections.title)
    take("HEADINGS", "\n".join(sections.headings))
    take("MAIN_CONTENT", sections.main_content)
    take("METADATA", sections.metadata)
    take("TABLES", "\n\n".join(sections.tables))
    take("REMAINING", sections.remaining_text)

    return "\n".join(parts)


def chunk_text(text: str, *, chunk_size: int, overlap: int = 200) -> list[str]:
    """
    Fallback fixed-size chunker (with overlap) for cases where we do have
    to split main_content itself across multiple LLM calls, e.g. very long
    articles. Overlap preserves cross-boundary context.
    """
    if chunk_size <= overlap:
        raise ValueError("chunk_size must be greater than overlap")
    if len(text) <= chunk_size:
        return [text] if text else []

    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks


def estimate_tokens(text: str) -> int:
    """Rough heuristic: ~4 characters per token for English text."""
    return max(1, len(text) // 4)
