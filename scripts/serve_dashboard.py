"""
Signal Ledger - LIVE dashboard server for the AI Data Intelligence Pipeline.

Unlike generate_dashboard.py (which produces a static snapshot HTML file),
this starts a tiny local web server that reads the SQLite database fresh on
every request. The page in your browser polls it every few seconds, so you
can leave it open while `python -m src.main run` is going and watch new
records appear automatically - no re-running any script needed.

Zero new dependencies - uses only Python's standard library.

Run:
    python scripts\\serve_dashboard.py

Then open in your browser:
    http://localhost:8000

Leave this running in its own terminal window (separate from the one
running the pipeline). Press Ctrl+C here to stop the server.
"""
from __future__ import annotations

import datetime
import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "processed" / "pipeline.db"
PORT = 8000

# Tables we know how to display, in tab order, with friendly labels and the
# columns we want to show (in priority order) if present. Any table not
# listed is ignored; for columns, we fall back to whatever the table
# actually has if none of the preferred names match - this way the
# dashboard doesn't break even if the schema differs slightly.
TABLE_CONFIG = [
    ("startups", "Startups", ["name", "canonical_name", "description", "url", "source_name"]),
    ("products", "Products", ["name", "canonical_name", "description", "url", "source_name"]),
    ("research_papers", "Research Papers", ["title", "authors", "arxiv_id", "github_url", "published"]),
    ("jobs", "Jobs", ["title", "canonical_company", "location", "url", "source_name"]),
    ("news", "News", ["headline", "canonical_company", "url", "source_name", "published_at"]),
    ("entity_mappings", "Entity Log", ["raw_name", "canonical_name", "match_method", "confidence"]),
]


def get_table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    try:
        cur = conn.execute(f"PRAGMA table_info({table})")
        return [row[1] for row in cur.fetchall()]
    except sqlite3.Error:
        return []


def fetch_snapshot() -> dict:
    if not DB_PATH.exists():
        return {
            "generated_at": datetime.datetime.utcnow().isoformat() + "Z",
            "tables": {},
            "error": f"Database not found yet at {DB_PATH}. Run the pipeline first.",
        }

    try:
        conn = sqlite3.connect(str(DB_PATH))
    except sqlite3.Error as exc:
        return {"generated_at": datetime.datetime.utcnow().isoformat() + "Z", "tables": {}, "error": str(exc)}

    conn.row_factory = sqlite3.Row
    tables_out: dict = {}

    try:
        existing = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    except sqlite3.Error:
        existing = set()

    for table_name, label, preferred_cols in TABLE_CONFIG:
        if table_name not in existing:
            continue
        actual_cols = get_table_columns(conn, table_name)
        if not actual_cols:
            continue
        cols = [c for c in preferred_cols if c in actual_cols] or actual_cols[:6]
        col_list = ", ".join(f'"{c}"' for c in cols)
        try:
            rows = conn.execute(
                f"SELECT {col_list} FROM {table_name} ORDER BY rowid DESC LIMIT 500"
            ).fetchall()
        except sqlite3.Error:
            rows = []
        tables_out[table_name] = {
            "label": label,
            "columns": cols,
            "rows": [[("" if r[c] is None else r[c]) for c in cols] for r in rows],
        }

    conn.close()

    return {
        "generated_at": datetime.datetime.utcnow().isoformat() + "Z",
        "tables": tables_out,
    }


INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Signal Ledger - Live</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;700&family=IBM+Plex+Mono:wght@400;500&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<style>
  :root {
    --bg: #0b0e14;
    --panel: #10141d;
    --border: #1e2531;
    --text: #e6e9ef;
    --muted: #838ea3;
    --amber: #f2a93c;
    --teal: #2fd4c4;
    --purple: #9b8cf2;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: 'Inter', sans-serif;
  }
  header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 24px 32px;
    border-bottom: 1px solid var(--border);
  }
  .brand { display: flex; align-items: baseline; gap: 12px; }
  .brand h1 {
    font-family: 'Space Grotesk', sans-serif;
    font-size: 20px;
    letter-spacing: 1px;
    margin: 0;
  }
  .brand span { color: var(--muted); font-size: 12px; letter-spacing: 2px; text-transform: uppercase; }
  .live {
    display: flex; align-items: center; gap: 8px;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 12px; color: var(--muted);
  }
  .dot {
    width: 8px; height: 8px; border-radius: 50%;
    background: var(--amber);
    box-shadow: 0 0 8px var(--amber);
    animation: pulse 2s infinite;
  }
  @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.3; } }
  main { padding: 24px 32px; }
  .stats { display: flex; gap: 16px; margin-bottom: 24px; }
  .stat {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 20px 24px;
    flex: 1;
  }
  .stat .num {
    font-family: 'Space Grotesk', sans-serif;
    font-size: 32px;
    font-weight: 700;
  }
  .stat .label { color: var(--muted); font-size: 12px; letter-spacing: 1px; text-transform: uppercase; margin-top: 4px; }
  .stat:nth-child(1) .num { color: var(--amber); }
  .stat:nth-child(2) .num { color: var(--teal); }
  .stat:nth-child(3) .num { color: var(--purple); }
  .tabs {
    display: flex; gap: 24px; border-bottom: 1px solid var(--border);
    margin-bottom: 16px; flex-wrap: wrap;
  }
  .tab {
    background: none; border: none; color: var(--muted);
    font-family: 'Space Grotesk', sans-serif; font-weight: 500; font-size: 14px;
    padding-bottom: 12px; cursor: pointer; border-bottom: 2px solid transparent;
  }
  .tab .count { font-family: 'IBM Plex Mono', monospace; font-size: 12px; margin-left: 4px; }
  .tab.active { color: var(--amber); border-bottom-color: var(--amber); }
  input#filter {
    width: 100%; background: var(--panel); border: 1px solid var(--border);
    border-radius: 8px; padding: 12px 16px; color: var(--text);
    font-family: 'Inter', sans-serif; margin-bottom: 16px;
  }
  input#filter::placeholder { color: var(--muted); }
  .panel {
    background: var(--panel); border: 1px solid var(--border); border-radius: 8px;
    min-height: 240px; overflow-x: auto;
  }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td {
    text-align: left; padding: 12px 16px; border-bottom: 1px solid var(--border);
    white-space: nowrap; max-width: 320px; overflow: hidden; text-overflow: ellipsis;
  }
  th { color: var(--muted); font-weight: 500; text-transform: uppercase; font-size: 11px; letter-spacing: 1px; }
  td { font-family: 'IBM Plex Mono', monospace; font-size: 12px; color: var(--text); }
  tr:last-child td { border-bottom: none; }
  .empty { text-align: center; padding: 80px 20px; color: var(--muted); }
  .empty b { color: var(--text); display: block; margin-bottom: 8px; font-size: 16px; }
  .empty code { background: var(--border); padding: 2px 6px; border-radius: 4px; }
</style>
</head>
<body>
<header>
  <div class="brand"><h1>SIGNAL LEDGER</h1><span>Live Pipeline Dashboard</span></div>
  <div class="live"><span class="dot"></span><span id="ts">connecting...</span></div>
</header>
<main>
  <div class="stats">
    <div class="stat"><div class="num" id="stat-records">0</div><div class="label">Records Collected</div></div>
    <div class="stat"><div class="num" id="stat-sources">0</div><div class="label">Active Sources</div></div>
    <div class="stat"><div class="num" id="stat-entities">0</div><div class="label">Entity Resolutions</div></div>
  </div>
  <div class="tabs" id="tabs"></div>
  <input id="filter" placeholder="Filter this view..." />
  <div class="panel" id="panel"></div>
</main>
<script>
let currentData = null;
let activeTable = null;

async function poll() {
  try {
    const res = await fetch('/api/data');
    const data = await res.json();
    currentData = data;
    if (!activeTable) {
      const keys = Object.keys(data.tables || {});
      if (keys.length) activeTable = keys[0];
    }
    render();
    document.getElementById('ts').textContent = 'updated ' + new Date(data.generated_at).toLocaleTimeString();
  } catch (e) {
    document.getElementById('ts').textContent = 'connection error';
  }
}

function render() {
  if (!currentData) return;
  const tables = currentData.tables || {};
  const tableKeys = Object.keys(tables);

  let totalRecords = 0, entityCount = 0;
  const sources = new Set();
  for (const key of tableKeys) {
    const t = tables[key];
    if (key === 'entity_mappings') { entityCount = t.rows.length; continue; }
    totalRecords += t.rows.length;
    const srcIdx = t.columns.indexOf('source_name');
    if (srcIdx !== -1) t.rows.forEach(r => r[srcIdx] && sources.add(r[srcIdx]));
  }
  document.getElementById('stat-records').textContent = totalRecords;
  document.getElementById('stat-sources').textContent = sources.size;
  document.getElementById('stat-entities').textContent = entityCount;

  const tabsEl = document.getElementById('tabs');
  tabsEl.innerHTML = tableKeys.map(key => {
    const t = tables[key];
    const active = key === activeTable ? 'active' : '';
    return `<button class="tab ${active}" data-key="${key}">${t.label}<span class="count">${t.rows.length}</span></button>`;
  }).join('');
  tabsEl.querySelectorAll('.tab').forEach(btn => {
    btn.onclick = () => { activeTable = btn.dataset.key; render(); };
  });

  const panel = document.getElementById('panel');
  const filterVal = (document.getElementById('filter').value || '').toLowerCase();

  if (!activeTable || !tables[activeTable]) {
    panel.innerHTML = `<div class="empty"><b>No data yet</b>Run the pipeline (<code>python -m src.main run</code>) to populate this ledger.</div>`;
    return;
  }

  const t = tables[activeTable];
  let rows = t.rows;
  if (filterVal) {
    rows = rows.filter(r => r.some(cell => String(cell).toLowerCase().includes(filterVal)));
  }

  if (!rows.length) {
    panel.innerHTML = `<div class="empty"><b>No ${t.label.toLowerCase()} recorded</b>Run the pipeline (<code>python -m src.main run</code>) to populate this ledger.</div>`;
    return;
  }

  const thead = '<tr>' + t.columns.map(c => `<th>${c}</th>`).join('') + '</tr>';
  const tbody = rows.map(r => '<tr>' + r.map(cell => `<td title="${String(cell).replace(/"/g, '&quot;')}">${String(cell).slice(0, 80)}</td>`).join('') + '</tr>').join('');
  panel.innerHTML = `<table><thead>${thead}</thead><tbody>${tbody}</tbody></table>`;
}

document.getElementById('filter').addEventListener('input', render);

poll();
setInterval(poll, 4000);
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002 - quiet the default access log
        pass

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, INDEX_HTML.encode("utf-8"), "text/html; charset=utf-8")
        elif self.path == "/api/data":
            snapshot = fetch_snapshot()
            self._send(200, json.dumps(snapshot).encode("utf-8"), "application/json")
        else:
            self._send(404, b"Not found", "text/plain")

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    if not DB_PATH.exists():
        print(f"Note: database not found yet at {DB_PATH}")
        print("The dashboard will show empty until you run the pipeline.")
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Signal Ledger LIVE dashboard running at http://localhost:{PORT}")
    print("Leave this window open. It auto-refreshes every 4 seconds.")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
