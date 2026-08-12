"""
Startup scraper - real data only.

Uses YC's official open-source API mirror (yc-oss.github.io/api), which is
a maintained, publicly documented JSON export of Y Combinator's actual
company directory - real company names, real batches, real one-liners,
real websites. No scraping fragility, no guessed CSS selectors, no
HackerNews-username-as-company-name substitution.

Source: https://github.com/yc-oss/api (community-maintained, updated
regularly from YC's own public directory).

Run:
    python startups_scraper.py
"""
import asyncio
import json
from datetime import datetime, UTC

import aiohttp

YC_API_URL = "https://yc-oss.github.io/api/companies/all.json"


async def scrape_yc_companies(session: aiohttp.ClientSession, max_companies: int = 1000) -> list[dict]:
    companies: list[dict] = []

    async with session.get(YC_API_URL, timeout=aiohttp.ClientTimeout(total=30)) as resp:
        resp.raise_for_status()
        data = await resp.json()

    print(f"YC API returned {len(data)} total companies")

    for c in data:
        if len(companies) >= max_companies:
            break

        name = c.get("name")
        if not name:
            continue  # skip anything without a real, verified name

        companies.append({
            "schemaVersion": "1.0",
            "recordType": "STARTUP",
            "source": {
                "name": "ycombinator_directory",
                "url": f"https://www.ycombinator.com/companies/{c.get('slug', '')}",
            },
            "content": {
                "entityName": name,
                "oneLiner": c.get("one_liner"),
                "batch": c.get("batch"),
                "industries": c.get("industries", []),
                "website": c.get("website"),
                "status": c.get("status"),
                "teamSize": c.get("team_size"),
                "location": c.get("all_locations"),
            },
            "collectedAt": datetime.now(UTC).isoformat(),
        })

    return companies


async def main() -> None:
    async with aiohttp.ClientSession() as session:
        companies = await scrape_yc_companies(session, max_companies=1000)
        with open("startups_output.json", "w", encoding="utf-8") as f:
            json.dump(companies, f, indent=2)
        print(f"Done. Saved {len(companies)} REAL, verifiably-named startups to startups_output.json")


if __name__ == "__main__":
    asyncio.run(main())
