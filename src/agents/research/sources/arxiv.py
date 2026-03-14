"""arXiv API client for fetching latest AI research papers."""

import httpx
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

ARXIV_API_URL = "http://export.arxiv.org/api/query"

AI_CATEGORIES = [
    "cs.AI", "cs.LG", "cs.CL", "cs.CV", "cs.NE",
    "cs.MA", "cs.RO", "stat.ML",
]


async def fetch_recent_papers(
    query: str = "artificial intelligence",
    categories: list[str] | None = None,
    max_results: int = 10,
    days_back: int = 3,
) -> list[dict]:
    """Fetch recent papers from arXiv matching query and categories."""
    cats = categories or AI_CATEGORIES
    cat_filter = " OR ".join(f"cat:{c}" for c in cats)
    search_query = f"({query}) AND ({cat_filter})"

    params = {
        "search_query": search_query,
        "start": 0,
        "max_results": max_results,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(ARXIV_API_URL, params=params)
        resp.raise_for_status()

    return _parse_arxiv_response(resp.text, days_back)


async def fetch_papers_by_topic(topic: str, max_results: int = 10) -> list[dict]:
    """Fetch papers for a specific topic like 'transformer architecture' or 'RLHF'."""
    cat_filter = " OR ".join(f"cat:{c}" for c in AI_CATEGORIES)
    search_query = f'all:"{topic}" AND ({cat_filter})'

    params = {
        "search_query": search_query,
        "start": 0,
        "max_results": max_results,
        "sortBy": "relevance",
        "sortOrder": "descending",
    }

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(ARXIV_API_URL, params=params)
        resp.raise_for_status()

    return _parse_arxiv_response(resp.text, days_back=30)


def _parse_arxiv_response(xml_text: str, days_back: int) -> list[dict]:
    """Parse arXiv Atom XML response into structured dicts."""
    ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
    root = ET.fromstring(xml_text)
    cutoff = datetime.utcnow() - timedelta(days=days_back)
    papers = []

    for entry in root.findall("atom:entry", ns):
        published_str = entry.findtext("atom:published", "", ns)
        try:
            published = datetime.fromisoformat(published_str.replace("Z", "+00:00"))
        except ValueError:
            continue

        if published.replace(tzinfo=None) < cutoff:
            continue

        authors = [
            a.findtext("atom:name", "", ns)
            for a in entry.findall("atom:author", ns)
        ]

        categories = [
            c.get("term", "")
            for c in entry.findall("atom:category", ns)
        ]

        paper = {
            "title": entry.findtext("atom:title", "", ns).strip().replace("\n", " "),
            "summary": entry.findtext("atom:summary", "", ns).strip().replace("\n", " "),
            "authors": authors,
            "categories": categories,
            "published": published_str,
            "url": entry.findtext("atom:id", "", ns),
            "pdf_url": "",
            "source": "arxiv",
        }

        for link in entry.findall("atom:link", ns):
            if link.get("title") == "pdf":
                paper["pdf_url"] = link.get("href", "")
                break

        papers.append(paper)

    return papers
