"""Semantic Scholar API client for AI research papers and citations."""

import httpx

BASE_URL = "https://api.semanticscholar.org/graph/v1"
SEARCH_URL = f"{BASE_URL}/paper/search"
PAPER_URL = f"{BASE_URL}/paper"

FIELDS = "title,abstract,authors,year,citationCount,url,publicationDate,externalIds,fieldsOfStudy"


async def search_papers(
    query: str,
    limit: int = 10,
    year: str | None = None,
    fields_of_study: list[str] | None = None,
    api_key: str = "",
) -> list[dict]:
    """Search for papers by query string."""
    params = {
        "query": query,
        "limit": limit,
        "fields": FIELDS,
    }
    if year:
        params["year"] = year
    if fields_of_study:
        params["fieldsOfStudy"] = ",".join(fields_of_study)

    headers = {}
    if api_key:
        headers["x-api-key"] = api_key

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(SEARCH_URL, params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    return [_format_paper(p) for p in data.get("data", [])]


async def get_paper_details(paper_id: str, api_key: str = "") -> dict | None:
    """Get detailed info about a specific paper by Semantic Scholar ID or DOI."""
    url = f"{PAPER_URL}/{paper_id}"
    params = {"fields": FIELDS + ",tldr,references.title"}
    headers = {}
    if api_key:
        headers["x-api-key"] = api_key

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(url, params=params, headers=headers)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return _format_paper(resp.json())


async def get_trending_papers(
    topic: str = "artificial intelligence",
    limit: int = 10,
    api_key: str = "",
) -> list[dict]:
    """Get highly-cited recent papers on a topic."""
    from datetime import datetime
    current_year = datetime.utcnow().year
    return await search_papers(
        query=topic,
        limit=limit,
        year=f"{current_year - 1}-{current_year}",
        fields_of_study=["Computer Science"],
        api_key=api_key,
    )


def _format_paper(paper: dict) -> dict:
    authors = paper.get("authors") or []
    return {
        "title": paper.get("title", ""),
        "summary": paper.get("abstract", "") or paper.get("tldr", {}).get("text", ""),
        "authors": [a.get("name", "") for a in authors],
        "citation_count": paper.get("citationCount", 0),
        "year": paper.get("year"),
        "published": paper.get("publicationDate", ""),
        "url": paper.get("url", ""),
        "fields": paper.get("fieldsOfStudy") or [],
        "external_ids": paper.get("externalIds") or {},
        "source": "semantic_scholar",
    }
