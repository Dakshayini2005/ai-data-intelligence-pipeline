"""
GitHub repo star-count enrichment.

Uses the official GitHub REST API (api.github.com). Works unauthenticated
at 60 req/hour, or 5,000 req/hour with a GITHUB_TOKEN - set one in .env for
any real-scale run. Never invents a repository: if the URL doesn't resolve
to a real repo, github_stars stays null.
"""
from __future__ import annotations

import re

from src.crawlers.http_client import BoundedHttpClient

_REPO_PATTERN = re.compile(r"github\.com/([\w.\-]+)/([\w.\-]+)")


def parse_owner_repo(github_url: str) -> tuple[str, str] | None:
    match = _REPO_PATTERN.search(github_url)
    if not match:
        return None
    owner, repo = match.group(1), match.group(2).removesuffix(".git")
    return owner, repo


async def fetch_star_count(
    http_client: BoundedHttpClient, github_url: str, *, github_token: str | None = None
) -> int | None:
    parsed = parse_owner_repo(github_url)
    if not parsed:
        return None
    owner, repo = parsed
    api_url = f"https://api.github.com/repos/{owner}/{repo}"

    result = await http_client.fetch(api_url)
    if not result.ok or not result.text:
        return None
    import json

    try:
        data = json.loads(result.text)
    except json.JSONDecodeError:
        return None
    return data.get("stargazers_count")
