"""Papers With Code API client for AI methodologies and SOTA results."""

import httpx

BASE_URL = "https://paperswithcode.com/api/v1"


async def fetch_trending_papers(limit: int = 10) -> list[dict]:
    """Fetch trending papers with code implementations."""
    url = f"{BASE_URL}/papers/"
    params = {"ordering": "-proceeding", "items_per_page": limit}

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(url, params=params)
        resp.raise_for_status()
        data = resp.json()

    papers = []
    for item in data.get("results", []):
        papers.append({
            "title": item.get("title", ""),
            "summary": item.get("abstract", "")[:500],
            "url": f"https://paperswithcode.com{item.get('url_abs', '')}",
            "pdf_url": item.get("url_pdf", ""),
            "arxiv_id": item.get("arxiv_id", ""),
            "published": item.get("published", ""),
            "authors": item.get("authors", []),
            "source": "papers_with_code",
        })

    return papers


async def fetch_sota_results(area: str = "computer-vision", limit: int = 5) -> list[dict]:
    """Fetch state-of-the-art results for a given area."""
    url = f"{BASE_URL}/evaluations/"
    params = {"ordering": "-metric_value", "items_per_page": limit}

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(url, params=params)
        if resp.status_code != 200:
            return []
        data = resp.json()

    return [
        {
            "task": item.get("task", ""),
            "dataset": item.get("dataset", ""),
            "metric": item.get("metric", ""),
            "value": item.get("metric_value"),
            "paper_title": item.get("paper_title", ""),
            "paper_url": item.get("paper_url", ""),
            "source": "papers_with_code_sota",
        }
        for item in data.get("results", [])
    ]


async def fetch_methods(query: str = "transformer", limit: int = 10) -> list[dict]:
    """Fetch AI methods/architectures from Papers With Code."""
    url = f"{BASE_URL}/methods/"
    params = {"q": query, "items_per_page": limit}

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(url, params=params)
        if resp.status_code != 200:
            return []
        data = resp.json()

    return [
        {
            "name": item.get("name", ""),
            "full_name": item.get("full_name", ""),
            "description": (item.get("description", "") or "")[:500],
            "url": f"https://paperswithcode.com{item.get('url', '')}",
            "introduced_year": item.get("introduced_year"),
            "source": "papers_with_code_methods",
        }
        for item in data.get("results", [])
    ]
