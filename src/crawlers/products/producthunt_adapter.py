"""
Product Hunt adapter - official GraphQL API (https://api.producthunt.com/v2/api/graphql).

Requires a developer token (PRODUCTHUNT_TOKEN in .env) - Product Hunt does not
expose bulk product data without authentication, and we do not scrape around
that wall (NON-NEGOTIABLE DATA INTEGRITY RULE: never fake successful access to
a protected source). This adapter is fully wired and will paginate through
`postsQuery` using cursor-based pagination the moment a token is supplied.
"""
from __future__ import annotations

import json
from typing import AsyncIterator, Optional

from src.crawlers.base import BaseSourceAdapter, RawDocument
from src.models.schemas import Source

_QUERY = """
query Posts($cursor: String) {
  posts(first: 50, after: $cursor, order: NEWEST) {
    edges {
      node {
        id
        name
        tagline
        description
        url
        website
        createdAt
        makers { name }
        topics(first: 5) { edges { node { name } } }
      }
    }
    pageInfo { hasNextPage endCursor }
  }
}
"""


class ProductHuntAdapter(BaseSourceAdapter):
    source_name = "producthunt"

    def __init__(self, http_client, *, api_token: Optional[str], max_pages: int = 25):
        super().__init__(http_client)
        self.api_token = api_token
        self.max_pages = max_pages

    async def discover(self) -> AsyncIterator[str]:
        # GraphQL: a single POST endpoint, pagination handled inside run().
        yield "https://api.producthunt.com/v2/api/graphql"

    async def fetch(self, url: str) -> RawDocument:
        # Not used directly - GraphQL POST handled in run() due to auth header + body needs.
        raise NotImplementedError("ProductHuntAdapter uses run() for GraphQL POST requests")

    async def run(self):
        if not self.api_token:
            yield RawDocument(
                source_name=self.source_name,
                url="https://api.producthunt.com/v2/api/graphql",
                ok=False,
                error="missing_producthunt_token: set PRODUCTHUNT_TOKEN in .env to enable this source",
            )
            return

        cursor = None
        for _ in range(self.max_pages):
            body = {"query": _QUERY, "variables": {"cursor": cursor}}
            # BoundedHttpClient.fetch() is GET-only by design (crawler layer);
            # GraphQL needs POST+auth, so we use a short-lived direct session here.
            import aiohttp

            async with aiohttp.ClientSession(
                headers={"Authorization": f"Bearer {self.api_token}", "Content-Type": "application/json"}
            ) as session:
                async with session.post("https://api.producthunt.com/v2/api/graphql", json=body) as resp:
                    if resp.status != 200:
                        yield RawDocument(
                            source_name=self.source_name, url="graphql", ok=False,
                            http_status=resp.status, error=f"HTTP {resp.status}",
                        )
                        return
                    data = await resp.json()

            edges = data.get("data", {}).get("posts", {}).get("edges", [])
            for edge in edges:
                node = edge["node"]
                yield RawDocument(
                    source_name=self.source_name,
                    url=node["url"],
                    ok=True,
                    title=node.get("name"),
                    visible_text=node.get("description") or node.get("tagline"),
                    metadata={
                        "website": node.get("website"),
                        "created_at": node.get("createdAt"),
                        "makers": [m["name"] for m in node.get("makers", [])],
                        "topics": [t["node"]["name"] for t in node.get("topics", {}).get("edges", [])],
                    },
                    content_hash=Source.hash_content(node["url"]),
                )

            page_info = data.get("data", {}).get("posts", {}).get("pageInfo", {})
            if not page_info.get("hasNextPage"):
                return
            cursor = page_info.get("endCursor")
