"""Lightweight HTML -> structured sections parsing (used to feed the chunker)."""
from __future__ import annotations

from bs4 import BeautifulSoup

from src.llm.chunking import ContentSections

_NOISE_TAGS = ["script", "style", "nav", "footer", "header", "aside", "form", "svg", "noscript"]


def extract_sections(html: str) -> ContentSections:
    soup = BeautifulSoup(html, "lxml")

    for tag in soup.find_all(_NOISE_TAGS):
        tag.decompose()

    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    elif soup.find("h1"):
        title = soup.find("h1").get_text(strip=True)

    headings = [h.get_text(strip=True) for h in soup.find_all(["h1", "h2", "h3"]) if h.get_text(strip=True)]

    main = soup.find("article") or soup.find("main") or soup.body or soup
    paragraphs = [p.get_text(" ", strip=True) for p in main.find_all("p")]
    main_content = "\n".join(p for p in paragraphs if p)

    meta_bits = []
    for meta in soup.find_all("meta"):
        name = meta.get("property") or meta.get("name")
        content = meta.get("content")
        if name and content and name.startswith(("og:", "article:", "twitter:")):
            meta_bits.append(f"{name}: {content}")
    metadata = "\n".join(meta_bits)

    tables = []
    for table in soup.find_all("table"):
        rows = [" | ".join(c.get_text(strip=True) for c in row.find_all(["td", "th"])) for row in table.find_all("tr")]
        tables.append("\n".join(rows))

    return ContentSections(
        title=title,
        headings=headings[:20],
        main_content=main_content,
        metadata=metadata,
        tables=tables[:5],
        remaining_text=soup.get_text(" ", strip=True)[:2000],
    )


def get_visible_text(html: str, *, limit: int = 5000) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup.find_all(_NOISE_TAGS):
        tag.decompose()
    return soup.get_text(" ", strip=True)[:limit]
