from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, UTC
from pathlib import Path

DB_PATH = Path("data/processed/pipeline.db")

SOURCES = {
    "research_papers": "papers_output.json",
    "startups": "startups_output.json",
    "products": "products_output.json",
}


def make_row(table, raw):
    content = raw.get("content", {}) or {}
    source = raw.get("source", {}) or {}
    url = source.get("url") or content.get("website") or content.get("paper_url")
    if not url:
        return None

    dedup_key = hashlib.sha256(url.encode("utf-8")).hexdigest()
    collected_at = raw.get("collectedAt") or datetime.now(UTC).isoformat()

    if table == "research_papers":
        return {
            "dedup_key": dedup_key,
            "title": content.get("title") or "Untitled",
            "github_url": content.get("github_url"),
            "github_stars": content.get("github_stars"),
            "published_date": content.get("published_date"),
            "source_name": source.get("name") or "unknown",
            "source_url": url,
            "collected_at": collected_at,
            "payload": json.dumps(content),
            "authors": json.dumps(content.get("authors")) if content.get("authors") else None,
            "paper_url": content.get("paper_url") or url,
            "url": url,
        }
    else:
        name = content.get("entityName") or content.get("productName") or content.get("name") or "Unknown"
        return {
            "dedup_key": dedup_key,
            "name": name,
            "canonical_name": name,
            "description": content.get("description") or content.get("oneLiner"),
            "source_name": source.get("name") or "unknown",
            "source_url": url,
            "collected_at": collected_at,
            "payload": json.dumps(content),
            "url": url,
        }


def get_columns(conn, table):
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()}


def load_file(conn, table, path):
    if not path.exists():
        print(f"  Skipping {table}: {path} not found")
        return 0

    with open(path, "r", encoding="utf-8") as f:
        records = json.load(f)
    if not records:
        print(f"  Skipping {table}: {path} is empty")
        return 0

    existing_cols = get_columns(conn, table)
    written, skipped = 0, 0

    for raw in records:
        row = make_row(table, raw)
        if not row:
            continue
        usable = {k: v for k, v in row.items() if k in existing_cols}
        if "dedup_key" not in usable:
            continue

        existing = conn.execute(
            f'SELECT id FROM "{table}" WHERE dedup_key=?', (usable["dedup_key"],)
        ).fetchone()

        try:
            if existing:
                set_clause = ", ".join(f'"{c}"=?' for c in usable if c != "dedup_key")
                conn.execute(
                    f'UPDATE "{table}" SET {set_clause} WHERE dedup_key=?',
                    [usable[c] for c in usable if c != "dedup_key"] + [usable["dedup_key"]],
                )
            else:
                cols = list(usable.keys())
                placeholders = ", ".join("?" for _ in cols)
                col_list = ", ".join(f'"{c}"' for c in cols)
                conn.execute(
                    f'INSERT INTO "{table}" ({col_list}) VALUES ({placeholders})',
                    [usable[c] for c in cols],
                )
            written += 1
        except sqlite3.IntegrityError as exc:
            skipped += 1
            if skipped <= 3:
                print(f"  [skip] {exc}")

    conn.commit()
    print(f"  Loaded {written} records into '{table}' from {path} ({skipped} skipped)")
    return written


def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=30)

    print(f"Loading structured (non-LLM) data into {DB_PATH} ...")
    total = 0
    for table, filename in SOURCES.items():
        total += load_file(conn, table, Path(filename))

    conn.close()
    print(f"\nDone. {total} total records loaded/updated - no LLM calls involved.")


if __name__ == "__main__":
    main()
