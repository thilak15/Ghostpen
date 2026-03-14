"""Product Hunt client for discovering trending AI startups and tools."""

import httpx
from datetime import datetime, timedelta

PH_API_URL = "https://api.producthunt.com/v2/api/graphql"

QUERY_TRENDING_POSTS = """
query {
  posts(order: VOTES, postedAfter: "%s", topic: "artificial-intelligence", first: %d) {
    edges {
      node {
        id
        name
        tagline
        description
        url
        votesCount
        commentsCount
        website
        createdAt
        topics {
          edges {
            node {
              name
            }
          }
        }
        makers {
          name
        }
      }
    }
  }
}
"""


async def fetch_trending_ai_products(
    api_token: str = "",
    limit: int = 10,
    days_back: int = 7,
) -> list[dict]:
    """Fetch trending AI products from Product Hunt."""
    if not api_token:
        return await _fetch_without_auth(limit)

    posted_after = (datetime.utcnow() - timedelta(days=days_back)).strftime("%Y-%m-%dT00:00:00Z")
    query = QUERY_TRENDING_POSTS % (posted_after, limit)

    headers = {
        "Authorization": f"Bearer {api_token}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(PH_API_URL, json={"query": query}, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    products = []
    edges = data.get("data", {}).get("posts", {}).get("edges", [])
    for edge in edges:
        node = edge.get("node", {})
        topics = [
            t["node"]["name"]
            for t in node.get("topics", {}).get("edges", [])
        ]
        makers = [m.get("name", "") for m in node.get("makers", [])]
        products.append({
            "name": node.get("name", ""),
            "tagline": node.get("tagline", ""),
            "description": (node.get("description", "") or "")[:500],
            "url": node.get("url", ""),
            "website": node.get("website", ""),
            "votes": node.get("votesCount", 0),
            "comments": node.get("commentsCount", 0),
            "topics": topics,
            "makers": makers,
            "created_at": node.get("createdAt", ""),
            "source": "product_hunt",
        })

    return products


async def _fetch_without_auth(limit: int = 10) -> list[dict]:
    """Fallback: scrape Product Hunt's public page for AI products."""
    url = "https://www.producthunt.com/topics/artificial-intelligence"
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        try:
            resp = await client.get(url)
            resp.raise_for_status()
        except Exception:
            return []

    return [{
        "name": "Product Hunt API token required for full data",
        "tagline": "Set PRODUCT_HUNT_API_TOKEN in .env for AI product listings",
        "url": url,
        "source": "product_hunt",
    }]
