import asyncio
import aiohttp
from bs4 import BeautifulSoup
import json
from datetime import datetime

async def scrape_arxiv_papers(session, category="cs.AI", max_papers=1000):
    papers = []
    start = 0
    batch = 100

    while len(papers) < max_papers:
        url = f"https://export.arxiv.org/api/query?search_query=cat:{category}&start={start}&max_results={batch}&sortBy=submittedDate&sortOrder=descending"
        
        async with session.get(url) as resp:
            text = await resp.text()
            soup = BeautifulSoup(text, "xml")
            entries = soup.find_all("entry")
            
            if not entries:
                break

            for entry in entries:
                papers.append({
                    "schemaVersion": "1.0",
                    "recordType": "RESEARCH_PAPER",
                    "source": {
                        "name": "arxiv",
                        "url": entry.find("id").text.strip()
                    },
                    "content": {
                        "title": entry.find("title").text.strip(),
                        "authors": [a.find("name").text for a in entry.find_all("author")],
                        "paper_url": entry.find("id").text.strip(),
                        "github_url": None,
                        "github_stars": None,
                        "published_date": entry.find("published").text.strip()
                    },
                    "collectedAt": datetime.utcnow().isoformat()
                })

            print(f"Fetched {len(papers)} papers so far...")
            start += batch
            await asyncio.sleep(1)  # be polite

    return papers[:max_papers]

async def main():
    async with aiohttp.ClientSession() as session:
        papers = await scrape_arxiv_papers(session, max_papers=1000)
        with open("papers_output.json", "w") as f:
            json.dump(papers, f, indent=2)
        print(f"Done! Saved {len(papers)} papers to papers_output.json")

asyncio.run(main())