"""Hacker News Algolia API client for trending AI discussions."""

import httpx
from datetime import datetime, timedelta

HN_SEARCH_URL = "https://hn.algolia.com/api/v1/search"
HN_SEARCH_DATE_URL = "https://hn.algolia.com/api/v1/search_by_date"

AI_KEYWORDS = [
    "AI", "artificial intelligence", "machine learning", "LLM",
    "GPT", "neural network", "deep learning", "transformer",
    "diffusion model", "reinforcement learning", "AI agent",
]


async def fetch_top_ai_stories(
    query: str | None = None,
    hours_back: int = 24,
    limit: int = 10,
) -> list[dict]:
    """Fetch top AI stories from Hacker News sorted by points."""
    search_query = query or " OR ".join(f'"{kw}"' for kw in AI_KEYWORDS[:5])
    cutoff = int((datetime.utcnow() - timedelta(hours=hours_back)).timestamp())

    params = {
        "query": search_query,
        "tags": "story",
        "numericFilters": f"created_at_i>{cutoff}",
        "hitsPerPage": limit,
    }

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(HN_SEARCH_URL, params=params)
        resp.raise_for_status()
        data = resp.json()

    stories = []
    for hit in data.get("hits", []):
        stories.append({
            "title": hit.get("title", ""),
            "url": hit.get("url", ""),
            "hn_url": f"https://news.ycombinator.com/item?id={hit.get('objectID', '')}",
            "points": hit.get("points", 0),
            "num_comments": hit.get("num_comments", 0),
            "author": hit.get("author", ""),
            "created_at": hit.get("created_at", ""),
            "source": "hackernews",
        })

    stories.sort(key=lambda x: x["points"], reverse=True)
    return stories


async def fetch_recent_ai_stories(hours_back: int = 48, limit: int = 15) -> list[dict]:
    """Fetch most recent AI stories sorted by date."""
    search_query = " OR ".join(f'"{kw}"' for kw in AI_KEYWORDS[:5])
    cutoff = int((datetime.utcnow() - timedelta(hours=hours_back)).timestamp())

    params = {
        "query": search_query,
        "tags": "story",
        "numericFilters": f"created_at_i>{cutoff}",
        "hitsPerPage": limit,
    }

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(HN_SEARCH_DATE_URL, params=params)
        resp.raise_for_status()
        data = resp.json()

    return [
        {
            "title": hit.get("title", ""),
            "url": hit.get("url", ""),
            "hn_url": f"https://news.ycombinator.com/item?id={hit.get('objectID', '')}",
            "points": hit.get("points", 0),
            "num_comments": hit.get("num_comments", 0),
            "author": hit.get("author", ""),
            "created_at": hit.get("created_at", ""),
            "source": "hackernews",
        }
        for hit in data.get("hits", [])
    ]
