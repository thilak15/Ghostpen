"""Instagram Graph API client for publishing posts."""

import asyncio
import structlog
import httpx

from src.config import settings

log = structlog.get_logger()

GRAPH_API_BASE = "https://graph.facebook.com/v21.0"


async def publish_photo(
    image_url: str,
    caption: str,
) -> dict:
    """Publish a single photo to Instagram.
    
    Instagram Graph API uses a two-step container model:
    1. Create a media container with the image URL and caption
    2. Publish the container
    
    Args:
        image_url: Publicly accessible URL of the image.
        caption: Post caption text (max 2200 chars).
    
    Returns:
        Dict with 'id' (post ID) and 'permalink' on success,
        or 'error' on failure.
    """
    account_id = settings.instagram_business_account_id
    access_token = settings.instagram_access_token

    if not account_id or not access_token:
        return {"error": "Instagram credentials not configured"}

    # Step 1: Create media container
    container_url = f"{GRAPH_API_BASE}/{account_id}/media"
    container_params = {
        "image_url": image_url,
        "caption": caption[:2200],
        "access_token": access_token,
    }

    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(container_url, data=container_params)
        data = resp.json()

        if "error" in data:
            log.error("instagram_container_failed", error=data["error"])
            return {"error": data["error"].get("message", "Container creation failed")}

        container_id = data.get("id")
        if not container_id:
            return {"error": "No container ID returned"}

        log.info("instagram_container_created", container_id=container_id)

        # Step 2: Wait for container to be ready (can take a few seconds)
        await _wait_for_container(client, container_id, access_token)

        # Step 3: Publish the container
        publish_url = f"{GRAPH_API_BASE}/{account_id}/media_publish"
        publish_params = {
            "creation_id": container_id,
            "access_token": access_token,
        }

        resp = await client.post(publish_url, data=publish_params)
        data = resp.json()

        if "error" in data:
            log.error("instagram_publish_failed", error=data["error"])
            return {"error": data["error"].get("message", "Publish failed")}

        post_id = data.get("id", "")
        log.info("instagram_post_published", post_id=post_id)

        permalink = await _get_permalink(client, post_id, access_token)

        return {"id": post_id, "permalink": permalink}


async def publish_carousel(
    image_urls: list[str],
    caption: str,
) -> dict:
    """Publish a carousel post with multiple images.
    
    Args:
        image_urls: List of publicly accessible image URLs (2-10 images).
        caption: Post caption text.
    
    Returns:
        Dict with 'id' and 'permalink' on success.
    """
    account_id = settings.instagram_business_account_id
    access_token = settings.instagram_access_token

    if not account_id or not access_token:
        return {"error": "Instagram credentials not configured"}

    async with httpx.AsyncClient(timeout=120) as client:
        # Step 1: Create individual item containers
        item_ids = []
        for img_url in image_urls[:10]:
            container_url = f"{GRAPH_API_BASE}/{account_id}/media"
            params = {
                "image_url": img_url,
                "is_carousel_item": "true",
                "access_token": access_token,
            }
            resp = await client.post(container_url, data=params)
            data = resp.json()

            if "id" in data:
                item_ids.append(data["id"])
            else:
                log.warning("carousel_item_failed", url=img_url, error=data.get("error"))

        if len(item_ids) < 2:
            return {"error": "Need at least 2 carousel items"}

        # Step 2: Create carousel container
        carousel_url = f"{GRAPH_API_BASE}/{account_id}/media"
        carousel_params = {
            "media_type": "CAROUSEL",
            "children": ",".join(item_ids),
            "caption": caption[:2200],
            "access_token": access_token,
        }
        resp = await client.post(carousel_url, data=carousel_params)
        data = resp.json()

        if "error" in data:
            return {"error": data["error"].get("message", "Carousel creation failed")}

        container_id = data.get("id")
        await _wait_for_container(client, container_id, access_token)

        # Step 3: Publish
        publish_url = f"{GRAPH_API_BASE}/{account_id}/media_publish"
        resp = await client.post(publish_url, data={
            "creation_id": container_id,
            "access_token": access_token,
        })
        data = resp.json()

        if "error" in data:
            return {"error": data["error"].get("message", "Carousel publish failed")}

        post_id = data.get("id", "")
        permalink = await _get_permalink(client, post_id, access_token)
        return {"id": post_id, "permalink": permalink}


async def _wait_for_container(client: httpx.AsyncClient, container_id: str, access_token: str, max_retries: int = 10):
    """Poll container status until it's ready for publishing."""
    for _ in range(max_retries):
        resp = await client.get(
            f"{GRAPH_API_BASE}/{container_id}",
            params={"fields": "status_code", "access_token": access_token},
        )
        data = resp.json()
        status = data.get("status_code", "")

        if status == "FINISHED":
            return
        if status == "ERROR":
            raise Exception(f"Container processing error: {data}")

        await asyncio.sleep(2)

    log.warning("container_wait_timeout", container_id=container_id)


async def _get_permalink(client: httpx.AsyncClient, post_id: str, access_token: str) -> str:
    """Get the permalink for a published post."""
    try:
        resp = await client.get(
            f"{GRAPH_API_BASE}/{post_id}",
            params={"fields": "permalink", "access_token": access_token},
        )
        return resp.json().get("permalink", "")
    except Exception:
        return ""
