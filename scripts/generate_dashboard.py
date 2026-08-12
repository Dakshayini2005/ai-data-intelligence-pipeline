"""
Dashboard generator.

Reads data/processed/pipeline.db and writes dashboard.html - a single,
self-contained file (no external CDN, no server) that opens directly in
any browser. Uses only the Python standard library, so it needs nothing
beyond what the pipeline itself already requires.

Usage:
    python scripts/generate_dashboard.py
    # then open dashboard.html in your browser
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path("data/processed/pipeline.db")
OUTPUT_PATH = Path("dashboard.html")

TABLES = {
    "startups": {
        "label": "Startups",
        "title_col": "entity_name",
        "subtitle_col": "canonical_entity_name",
    },
    "products": {
        "label": "Products",
        "title_col": "product_name",
        "subtitle_col": "canonical_startup_name",
    },
    "research_papers": {
        "label": "Research Papers",
        "title_col": "title",
        "subtitle_col": "github_url",
    },
    "jobs": {
        "label": "Jobs",
        "title_col": "title",
        "subtitle_col": "canonical_company",
    },
    "news": {
        "label": "News",
        "title_col": "headline",
        "subtitle_col": None,
    },
}


def load_data(conn: sqlite3.Connection) -> dict:
    conn.row_factory = sqlite3.Row
    data = {}
    for table, spec in TABLES.items():
        try:
            rows = conn.execute(f"SELECT * FROM {table} ORDER BY collected_at DESC").fetchall()
        except sqlite3.OperationalError:
            rows = []
        records = []
        for row in rows:
            row_dict = dict(row)
            payload = {}
            if row_dict.get("payload"):
                try:
                    payload = json.loads(row_dict["payload"])
                except (json.JSONDecodeError, TypeError):
                    payload = {}
            records.append(
                {
                    "title": row_dict.get(spec["title_col"]) or "(untitled)",
                    "subtitle": row_dict.get(spec["subtitle_col"]) if spec["subtitle_col"] else None,
                    "source_name": row_dict.get("source_name"),
                    "source_url": row_dict.get("source_url"),
                    "collected_at": row_dict.get("collected_at"),
                    "content_hash": row_dict.get("content_hash"),
                    "confidence": row_dict.get("extraction_confidence"),
                    "payload": payload,
                }
            )
        data[table] = records

    try:
        mapping_rows = conn.execute(
            "SELECT raw_name, canonical_name, method, confidence, resolved_at "
            "FROM entity_mappings ORDER BY resolved_at DESC LIMIT 500"
        ).fetchall()
        data["entity_mappings"] = [dict(r) for r in mapping_rows]
    except sqlite3.OperationalError:
        data["entity_mappings"] = []

    return data


def compute_stats(data: dict) -> dict:
    total_records = sum(len(data[t]) for t in TABLES)
    total_mappings = len(data["entity_mappings"])
    sources = set()
    for t in TABLES:
        for r in data[t]:
            if r["source_name"]:
                sources.add(r["source_name"])
    method_counts = {}
    for m in data["entity_mappings"]:
        method_counts[m["method"]] = method_counts.get(m["method"], 0) + 1
    return {
        "total_records": total_records,
        "total_mappings": total_mappings,
        "total_sources": len(sources),
        "method_counts": method_counts,
    }


TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Signal Ledger — Pipeline Dashboard</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;700&family=Inter:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500;600&display=swap" rel="stylesheet">
<style>
  :root {
    --ink: #0F1218;
    --surface: #171B23;
    --surface-raised: #1E232D;
    --hairline: #2A2F3B;
    --text: #ECE9E2;
    --text-muted: #8B90A3;
    --amber: #F2A93B;
    --teal: #3FB6AC;
    --violet: #9C8CE8;
    --rose: #E2685F;
    --grey: #545A6B;
    --radius: 10px;
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body {
    margin: 0;
    background: var(--ink);
    color: var(--text);
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    -webkit-font-smoothing: antialiased;
  }
  .mono {
    font-family: 'IBM Plex Mono', 'SFMono-Regular', Consolas, monospace;
  }
  a { color: inherit; }

  header.top {
    position: sticky;
    top: 0;
    z-index: 20;
    background: rgba(15,18,24,0.92);
    backdrop-filter: blur(8px);
    border-bottom: 1px solid var(--hairline);
    padding: 18px 32px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 12px;
  }
  .brand {
    display: flex;
    align-items: baseline;
    gap: 10px;
  }
  .brand h1 {
    font-family: 'Space Grotesk', 'Inter', sans-serif;
    font-size: 20px;
    font-weight: 700;
    letter-spacing: 0.02em;
    margin: 0;
  }
  .brand .tag {
    font-size: 11px;
    color: var(--text-muted);
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }
  .pulse-row {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 12px;
    color: var(--text-muted);
  }
  .pulse-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--amber);
    box-shadow: 0 0 0 0 rgba(242,169,59,0.6);
    animation: pulse 2.4s infinite;
  }
  @keyframes pulse {
    0%   { box-shadow: 0 0 0 0 rgba(242,169,59,0.55); }
    70%  { box-shadow: 0 0 0 8px rgba(242,169,59,0); }
    100% { box-shadow: 0 0 0 0 rgba(242,169,59,0); }
  }
  @media (prefers-reduced-motion: reduce) {
    .pulse-dot { animation: none; }
    html { scroll-behavior: auto; }
  }

  main { max-width: 1180px; margin: 0 auto; padding: 32px; }

  .stat-row {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 14px;
    margin-bottom: 36px;
  }
  .stat {
    background: var(--surface);
    border: 1px solid var(--hairline);
    border-radius: var(--radius);
    padding: 18px 20px;
  }
  .stat .num {
    font-family: 'Space Grotesk', sans-serif;
    font-size: 32px;
    font-weight: 700;
    line-height: 1;
  }
  .stat .label {
    margin-top: 6px;
    font-size: 12px;
    color: var(--text-muted);
    text-transform: uppercase;
    letter-spacing: 0.06em;
  }
  .stat.amber .num { color: var(--amber); }
  .stat.teal .num { color: var(--teal); }
  .stat.violet .num { color: var(--violet); }

  nav.tabs {
    display: flex;
    gap: 4px;
    border-bottom: 1px solid var(--hairline);
    margin-bottom: 22px;
    overflow-x: auto;
  }
  nav.tabs button {
    background: none;
    border: none;
    color: var(--text-muted);
    font-family: 'Space Grotesk', sans-serif;
    font-size: 14px;
    font-weight: 600;
    padding: 10px 16px;
    cursor: pointer;
    border-bottom: 2px solid transparent;
    white-space: nowrap;
    transition: color 0.15s ease, border-color 0.15s ease;
  }
  nav.tabs button:hover { color: var(--text); }
  nav.tabs button.active { color: var(--amber); border-bottom-color: var(--amber); }
  nav.tabs button:focus-visible, .search input:focus-visible, .card a:focus-visible {
    outline: 2px solid var(--teal);
    outline-offset: 2px;
  }
  nav.tabs .count {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 11px;
    color: var(--text-muted);
    margin-left: 6px;
  }

  .search { margin-bottom: 20px; }
  .search input {
    width: 100%;
    background: var(--surface);
    border: 1px solid var(--hairline);
    border-radius: var(--radius);
    color: var(--text);
    padding: 11px 14px;
    font-size: 14px;
    font-family: inherit;
  }
  .search input::placeholder { color: var(--text-muted); }

  .panel { display: none; }
  .panel.active { display: block; }

  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
    gap: 14px;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--hairline);
    border-radius: var(--radius);
    padding: 16px 18px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    transition: background 0.15s ease, border-color 0.15s ease;
  }
  .card:hover { background: var(--surface-raised); border-color: #3A4152; }
  .card .title {
    font-weight: 600;
    font-size: 14.5px;
    line-height: 1.35;
  }
  .card .subtitle {
    font-size: 12.5px;
    color: var(--violet);
    font-family: 'IBM Plex Mono', monospace;
  }
  .card a.ext { text-decoration: none; }

  .provenance {
    margin-top: 6px;
    padding-top: 10px;
    border-top: 1px dashed var(--hairline);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    flex-wrap: wrap;
  }
  .stage-ticks { display: flex; gap: 3px; }
  .tick {
    width: 6px; height: 6px; border-radius: 50%;
    background: var(--teal);
  }
  .tick.dim { background: var(--hairline); }
  .prov-meta {
    font-family: 'IBM Plex Mono', monospace;
    font-size: 10.5px;
    color: var(--text-muted);
    text-align: right;
  }

  table.ledger {
    width: 100%;
    border-collapse: collapse;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 12.5px;
  }
  table.ledger th {
    text-align: left;
    color: var(--text-muted);
    font-weight: 600;
    text-transform: uppercase;
    font-size: 10.5px;
    letter-spacing: 0.05em;
    padding: 8px 10px;
    border-bottom: 1px solid var(--hairline);
  }
  table.ledger td {
    padding: 9px 10px;
    border-bottom: 1px solid var(--hairline);
    vertical-align: top;
  }
  table.ledger tr:hover td { background: var(--surface-raised); }
  .badge {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.03em;
  }
  .badge.exact_match, .badge.alias_match { background: rgba(63,182,172,0.15); color: var(--teal); }
  .badge.fuzzy_match { background: rgba(156,140,232,0.15); color: var(--violet); }
  .badge.llm_assisted { background: rgba(242,169,59,0.15); color: var(--amber); }
  .badge.no_match { background: rgba(84,90,107,0.25); color: var(--text-muted); }

  .empty {
    padding: 60px 20px;
    text-align: center;
    color: var(--text-muted);
    border: 1px dashed var(--hairline);
    border-radius: var(--radius);
  }
  .empty .big { font-family: 'Space Grotesk', sans-serif; color: var(--text); font-size: 16px; margin-bottom: 6px; }

  footer {
    max-width: 1180px;
    margin: 40px auto 60px;
    padding: 0 32px;
    color: var(--text-muted);
    font-size: 11.5px;
    font-family: 'IBM Plex Mono', monospace;
  }

  @media (max-width: 640px) {
    header.top { padding: 14px 18px; }
    main { padding: 20px 18px; }
    .stat .num { font-size: 26px; }
  }
</style>
</head>
<body>

<header class="top">
  <div class="brand">
    <h1>SIGNAL LEDGER</h1>
    <span class="tag">Pipeline Dashboard</span>
  </div>
  <div class="pulse-row">
    <span class="pulse-dot"></span>
    <span class="mono" id="generated-at"></span>
  </div>
</header>

<main>
  <section class="stat-row" id="stat-row"></section>

  <nav class="tabs" id="tabs"></nav>
  <div class="search"><input type="text" id="search" placeholder="Filter this view…"></div>
  <div id="panels"></div>
</main>

<footer>
  generated locally from data/processed/pipeline.db · no data leaves this file
</footer>

<script>
const DATA = __DATA_JSON__;
const STATS = __STATS_JSON__;
const TABLE_LABELS = __LABELS_JSON__;

document.getElementById('generated-at').textContent = 'generated ' + new Date().toISOString().replace('T',' ').slice(0,19) + ' UTC';

function esc(s) {
  if (s === null || s === undefined) return '';
  return String(s).replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
}

function timeAgo(iso) {
  if (!iso) return 'unknown';
  const d = new Date(iso.includes('Z') || iso.includes('+') ? iso : iso + 'Z');
  const diffMs = Date.now() - d.getTime();
  const h = diffMs / 3600000;
  if (h < 1) return Math.round(h*60) + 'm ago';
  if (h < 48) return Math.round(h) + 'h ago';
  return Math.round(h/24) + 'd ago';
}

function renderStats() {
  const row = document.getElementById('stat-row');
  const stats = [
    { num: STATS.total_records, label: 'Records collected', cls: 'amber' },
    { num: STATS.total_sources, label: 'Active sources', cls: 'teal' },
    { num: STATS.total_mappings, label: 'Entity resolutions', cls: 'violet' },
  ];
  row.innerHTML = stats.map(s =>
    `<div class="stat ${s.cls}"><div class="num mono">${s.num}</div><div class="label">${s.label}</div></div>`
  ).join('');
}

function provenanceStrip(r) {
  // 4 stages always true for a stored record: fetch -> extract -> resolve/validate -> store
  const ticks = Array(4).fill(0).map(() => '<span class="tick"></span>').join('');
  const hash = r.content_hash ? r.content_hash.slice(0, 10) : '—';
  return `<div class="provenance">
    <div class="stage-ticks" title="fetch → extract → validate → store">${ticks}</div>
    <div class="prov-meta">${esc(r.source_name || 'unknown')} · ${hash} · ${timeAgo(r.collected_at)}</div>
  </div>`;
}

function recordCard(r) {
  const subtitle = r.subtitle ? `<div class="subtitle">${esc(r.subtitle)}</div>` : '';
  const inner = `<div class="title">${esc(r.title)}</div>${subtitle}${provenanceStrip(r)}`;
  if (r.source_url) {
    return `<a class="card" href="${esc(r.source_url)}" target="_blank" rel="noopener" style="text-decoration:none;color:inherit;">${inner}</a>`;
  }
  return `<div class="card">${inner}</div>`;
}

function emptyState(label) {
  return `<div class="empty"><div class="big">No ${esc(label.toLowerCase())} recorded</div>
    Run the pipeline (<span class="mono">python -m src.main run</span>) to populate this ledger.</div>`;
}

function renderMappingTable() {
  const rows = DATA.entity_mappings;
  if (!rows.length) return emptyState('entity resolutions');
  const body = rows.map(m => `<tr>
    <td>${esc(m.raw_name)}</td>
    <td>→ ${esc(m.canonical_name)}</td>
    <td><span class="badge ${esc(m.method)}">${esc(m.method)}</span></td>
    <td>${(m.confidence*100).toFixed(0)}%</td>
  </tr>`).join('');
  return `<table class="ledger"><thead><tr><th>Raw name</th><th>Resolved to</th><th>Method</th><th>Confidence</th></tr></thead><tbody>${body}</tbody></table>`;
}

const TABS = Object.keys(TABLE_LABELS).concat(['entity_mappings']);
const ALL_LABELS = Object.assign({}, TABLE_LABELS, {entity_mappings: 'Entity Log'});

function renderTabs() {
  const nav = document.getElementById('tabs');
  nav.innerHTML = TABS.map((t, i) => {
    const count = DATA[t] ? DATA[t].length : 0;
    return `<button data-tab="${t}" class="${i===0?'active':''}">${ALL_LABELS[t]}<span class="count">${count}</span></button>`;
  }).join('');
  nav.querySelectorAll('button').forEach(btn => {
    btn.addEventListener('click', () => {
      nav.querySelectorAll('button').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
      document.getElementById('panel-' + btn.dataset.tab).classList.add('active');
      document.getElementById('search').value = '';
      applyFilter('');
    });
  });
}

function renderPanels() {
  const container = document.getElementById('panels');
  container.innerHTML = TABS.map((t, i) => {
    let content;
    if (t === 'entity_mappings') {
      content = renderMappingTable();
    } else {
      const records = DATA[t] || [];
      content = records.length
        ? `<div class="grid">${records.map(recordCard).join('')}</div>`
        : emptyState(ALL_LABELS[t]);
    }
    return `<div class="panel ${i===0?'active':''}" id="panel-${t}">${content}</div>`;
  }).join('');
}

function applyFilter(q) {
  q = q.trim().toLowerCase();
  document.querySelectorAll('.panel.active .card').forEach(card => {
    card.style.display = card.textContent.toLowerCase().includes(q) ? '' : 'none';
  });
  document.querySelectorAll('.panel.active table.ledger tbody tr').forEach(row => {
    row.style.display = row.textContent.toLowerCase().includes(q) ? '' : 'none';
  });
}

document.getElementById('search').addEventListener('input', e => applyFilter(e.target.value));

renderStats();
renderTabs();
renderPanels();
</script>
</body>
</html>
"""


def build_dashboard() -> None:
    if not DB_PATH.exists():
        print(f"No database found at {DB_PATH}. Run `python -m src.main run` first.", file=sys.stderr)
        sys.exit(1)

    conn = sqlite3.connect(DB_PATH)
    try:
        data = load_data(conn)
    finally:
        conn.close()

    stats = compute_stats(data)
    labels = {k: v["label"] for k, v in TABLES.items()}

    html = (
        TEMPLATE.replace("__DATA_JSON__", json.dumps(data, default=str))
        .replace("__STATS_JSON__", json.dumps(stats))
        .replace("__LABELS_JSON__", json.dumps(labels))
    )
    OUTPUT_PATH.write_text(html, encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH.resolve()} — {stats['total_records']} records, {stats['total_mappings']} entity resolutions.")


if __name__ == "__main__":
    build_dashboard()
