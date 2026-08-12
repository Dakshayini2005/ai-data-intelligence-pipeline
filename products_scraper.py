import asyncio
import json
from datetime import datetime, UTC

import aiohttp

HF_MODELS_URL = "https://huggingface.co/api/models"
HF_SPACES_URL = "https://huggingface.co/api/spaces"


async def scrape_hf_models(session, limit):
    products = []
    params = {"sort": "downloads", "direction": "-1", "limit": str(limit)}
    async with session.get(HF_MODELS_URL, params=params, timeout=aiohttp.ClientTimeout(total=30)) as resp:
        resp.raise_for_status()
        data = await resp.json()
    for m in data:
        model_id = m.get("id")
        if not model_id:
            continue
        products.append({
            "schemaVersion": "1.0",
            "recordType": "PRODUCT",
            "source": {"name": "huggingface_models", "url": f"https://huggingface.co/{model_id}"},
            "content": {
                "productName": model_id,
                "maintainer": model_id.split("/")[0] if "/" in model_id else None,
                "description": None,
                "downloads": m.get("downloads"),
                "likes": m.get("likes"),
                "pipelineTag": m.get("pipeline_tag"),
                "license": (m.get("tags") or [None])[0],
            },
            "collectedAt": datetime.now(UTC).isoformat(),
        })
    return products


async def scrape_hf_spaces(session, limit):
    products = []
    params = {"sort": "likes", "direction": "-1", "limit": str(limit)}
    async with session.get(HF_SPACES_URL, params=params, timeout=aiohttp.ClientTimeout(total=30)) as resp:
        resp.raise_for_status()
        data = await resp.json()
    for s in data:
        space_id = s.get("id")
        if not space_id:
            continue
        products.append({
            "schemaVersion": "1.0",
            "recordType": "PRODUCT",
            "source": {"name": "huggingface_spaces", "url": f"https://huggingface.co/spaces/{space_id}"},
            "content": {
                "productName": space_id,
                "maintainer": space_id.split("/")[0] if "/" in space_id else None,
                "description": None,
                "likes": s.get("likes"),
                "sdk": s.get("sdk"),
                "license": None,
            },
            "collectedAt": datetime.now(UTC).isoformat(),
        })
    return products


async def main():
    async with aiohttp.ClientSession(headers={"User-Agent": "ai-data-intelligence-pipeline/1.0"}) as session:
        models = await scrape_hf_models(session, limit=600)
        print(f"Fetched {len(models)} real models")
        spaces = await scrape_hf_spaces(session, limit=400)
        print(f"Fetched {len(spaces)} real spaces (apps)")
        products = models + spaces
        with open("products_output.json", "w", encoding="utf-8") as f:
            json.dump(products, f, indent=2)
        print(f"Done. Saved {len(products)} REAL, verifiable product records to products_output.json")


if __name__ == "__main__":
    asyncio.run(main())
