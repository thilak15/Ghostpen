"""HuggingFace Daily Papers client."""

import httpx
from datetime import datetime

HF_PAPERS_URL = "https://huggingface.co/api/daily_papers"


async def fetch_daily_papers(limit: int = 10) -> list[dict]:
    """Fetch trending papers from HuggingFace Daily Papers."""
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(HF_PAPERS_URL)
        resp.raise_for_status()
        data = resp.json()

    papers = []
    for item in data[:limit]:
        paper_info = item.get("paper", {})
        papers.append({
            "title": paper_info.get("title", ""),
            "summary": paper_info.get("summary", ""),
            "authors": [
                a.get("name", "") or a.get("user", {}).get("fullname", "")
                for a in paper_info.get("authors", [])
            ],
            "url": f"https://huggingface.co/papers/{paper_info.get('id', '')}",
            "arxiv_id": paper_info.get("id", ""),
            "upvotes": item.get("paper", {}).get("upvotes", 0),
            "published": paper_info.get("publishedAt", ""),
            "source": "huggingface",
        })

    return papers


async def fetch_trending_models(limit: int = 5) -> list[dict]:
    """Fetch trending models from HuggingFace (useful for methodology posts)."""
    url = "https://huggingface.co/api/models"
    params = {"sort": "trending", "limit": limit}

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        data = resp.json()

    models = []
    for item in data:
        models.append({
            "model_id": item.get("modelId", ""),
            "author": item.get("author", ""),
            "downloads": item.get("downloads", 0),
            "likes": item.get("likes", 0),
            "pipeline_tag": item.get("pipeline_tag", ""),
            "tags": item.get("tags", [])[:10],
            "url": f"https://huggingface.co/{item.get('modelId', '')}",
            "source": "huggingface_models",
        })

    return models
