"""
Source registry.

This is the single place that lists every configured source. Adding a new
RSS-based news or job source is a one-line addition here - no new code
required, because RssAdapter/RemoteOkAdapter are generic. Sources were
selected against the SOURCE STRATEGY criteria: public, stable, structured,
no aggressive anti-bot protection.
"""
from __future__ import annotations

# --- Research papers ---------------------------------------------------------
ARXIV_CATEGORIES = ["cs.AI", "cs.LG", "cs.CL", "cs.CV"]

# --- News (5 sources, all verified-live public RSS feeds) -------------------
NEWS_FEEDS = [
    {"source_name": "techcrunch_ai", "feed_url": "https://techcrunch.com/category/artificial-intelligence/feed/"},
    {"source_name": "venturebeat_ai", "feed_url": "https://venturebeat.com/category/ai/feed/"},
    {"source_name": "theverge_ai", "feed_url": "https://www.theverge.com/ai-artificial-intelligence/rss/index.xml"},
    {"source_name": "mit_tech_review", "feed_url": "https://www.technologyreview.com/feed/"},
    {"source_name": "huggingface_blog", "feed_url": "https://huggingface.co/blog/feed.xml"},
]

# --- Jobs (5 sources) ---------------------------------------------------------
# 4 are generic RSS feeds handled by RssAdapter; RemoteOK uses its own JSON-API
# adapter (RemoteOkAdapter) since it doesn't publish RSS.
JOB_RSS_FEEDS = [
    {"source_name": "wwr_programming", "feed_url": "https://weworkremotely.com/categories/remote-programming-jobs.rss"},
    {"source_name": "wwr_all_jobs", "feed_url": "https://weworkremotely.com/remote-jobs.rss"},
    {"source_name": "remotive_all_jobs", "feed_url": "https://remotive.com/remote-jobs/feed"},
    {"source_name": "python_org_jobs", "feed_url": "https://www.python.org/jobs/feed/rss/"},
]
JOB_JSON_SOURCES = [
    {"source_name": "remoteok", "tag_filter": "ai"},
]

# --- Startups / Products ------------------------------------------------------
# Neither has a single authoritative free-and-open bulk API at the 1,000+ scale
# without an account/API key (Crunchbase, PitchBook = paid; Product Hunt and
# Y Combinator's directory require OAuth/API tokens respectively for bulk pull).
# Adapters below are wired to the correct, legitimate API shape and will work
# once an API key is supplied via .env - this keeps the "never fabricate,
# never fake successful scraping" rule intact instead of scraping around a
# login wall. See docs/architecture.md -> "Anti-Bot / Startup+Product Sourcing".
PRODUCTHUNT_GRAPHQL_URL = "https://api.producthunt.com/v2/api/graphql"
YC_COMPANIES_API_HINT = "https://www.ycombinator.com/companies (requires headless render; see architecture doc)"
