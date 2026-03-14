"""Dev.to API client for publishing articles."""

import structlog
import httpx

from src.config import settings

log = structlog.get_logger()

DEVTO_API_BASE = "https://dev.to/api"


async def publish_article(
    title: str,
    body_markdown: str,
    tags: list[str],
    cover_image_url: str = "",
    published: bool = True,
    series: str = "",
) -> dict:
    """Publish an article to Dev.to.
    
    Args:
        title: Article title.
        body_markdown: Full article body in markdown.
        tags: List of up to 4 tags.
        cover_image_url: URL for the cover image.
        published: If True, publish immediately. If False, save as draft.
        series: Optional series name to group articles.
    
    Returns:
        Dict with 'id', 'url', 'title' on success, or 'error' on failure.
    """
    api_key = settings.devto_api_key
    if not api_key:
        return {"error": "Dev.to API key not configured"}

    headers = {
        "api-key": api_key,
        "Content-Type": "application/json",
    }

    article_data = {
        "article": {
            "title": title[:128],
            "body_markdown": body_markdown,
            "published": published,
            "tags": [t.lower().replace(" ", "").replace("-", "")[:30] for t in tags[:4]],
        }
    }

    if cover_image_url:
        article_data["article"]["main_image"] = cover_image_url

    if series:
        article_data["article"]["series"] = series

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            f"{DEVTO_API_BASE}/articles",
            json=article_data,
            headers=headers,
        )

        if resp.status_code == 201:
            data = resp.json()
            result = {
                "id": str(data.get("id", "")),
                "url": data.get("url", ""),
                "title": data.get("title", ""),
                "slug": data.get("slug", ""),
            }
            log.info("devto_article_published", **result)
            return result
        else:
            error_data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {"message": resp.text}
            log.error("devto_publish_failed", status=resp.status_code, error=error_data)
            return {"error": error_data.get("error", error_data.get("message", f"HTTP {resp.status_code}"))}


async def update_article(article_id: str, **fields) -> dict:
    """Update an existing Dev.to article."""
    api_key = settings.devto_api_key
    if not api_key:
        return {"error": "Dev.to API key not configured"}

    headers = {
        "api-key": api_key,
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.put(
            f"{DEVTO_API_BASE}/articles/{article_id}",
            json={"article": fields},
            headers=headers,
        )

        if resp.status_code == 200:
            data = resp.json()
            return {"id": str(data.get("id")), "url": data.get("url", "")}
        else:
            return {"error": f"Update failed: HTTP {resp.status_code}"}


async def get_my_articles(per_page: int = 10, page: int = 1) -> list[dict]:
    """Get your published articles."""
    api_key = settings.devto_api_key
    if not api_key:
        return []

    headers = {"api-key": api_key}

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(
            f"{DEVTO_API_BASE}/articles/me/published",
            params={"per_page": per_page, "page": page},
            headers=headers,
        )

        if resp.status_code == 200:
            return resp.json()
        return []
