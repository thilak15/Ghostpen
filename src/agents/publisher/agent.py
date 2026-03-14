"""Publisher Agent: publishes approved posts to Instagram and Dev.to."""

import structlog
from datetime import datetime

from src.db.database import update_post_status, get_post
from src.db.models import PostStatus
from src.agents.publisher import instagram, devto
from src.agents.approval.agent import notify_published

log = structlog.get_logger()


async def publish_post(post_id: int) -> dict:
    """Publish an approved post to all platforms.
    
    Returns a dict with results from each platform.
    """
    post = await get_post(post_id)
    if not post:
        return {"error": f"Post {post_id} not found"}

    if post.status != PostStatus.APPROVED:
        return {"error": f"Post {post_id} is not approved (status: {post.status.value})"}

    log.info("publishing_post", post_id=post_id, category=post.category.value)
    results = {}

    # Publish to Instagram
    ig_result = await _publish_instagram(post)
    results["instagram"] = ig_result

    # Publish to Dev.to
    devto_result = await _publish_devto(post)
    results["devto"] = devto_result

    # Update post status
    any_success = not ig_result.get("error") or not devto_result.get("error")

    if any_success:
        update_fields = {
            "published_at": datetime.utcnow(),
        }

        if not ig_result.get("error"):
            update_fields["instagram_post_id"] = ig_result.get("id", "")
            update_fields["instagram_post_url"] = ig_result.get("permalink", "")

        if not devto_result.get("error"):
            update_fields["devto_article_id"] = devto_result.get("id", "")
            update_fields["devto_article_url"] = devto_result.get("url", "")

        await update_post_status(post_id, PostStatus.PUBLISHED, **update_fields)

        await notify_published(
            post_id,
            instagram_url=ig_result.get("permalink", ""),
            devto_url=devto_result.get("url", ""),
        )

        log.info("post_published", post_id=post_id, results=results)
    else:
        await update_post_status(post_id, PostStatus.FAILED)
        log.error("post_publish_failed", post_id=post_id, results=results)

    return results


async def _publish_instagram(post) -> dict:
    """Publish to Instagram."""
    if not post.image_public_url:
        return {"error": "No public image URL available"}

    caption = post.instagram_caption or ""
    if post.hashtags:
        hashtag_str = " ".join(post.hashtags[:30])
        caption = f"{caption}\n\n.\n.\n.\n{hashtag_str}"

    try:
        result = await instagram.publish_photo(
            image_url=post.image_public_url,
            caption=caption,
        )
        return result
    except Exception as e:
        log.error("instagram_publish_error", error=str(e))
        return {"error": str(e)}


async def _publish_devto(post) -> dict:
    """Publish to Dev.to."""
    title = post.optimized_title or post.devto_title
    body = post.devto_body

    if not title or not body:
        return {"error": "Missing Dev.to title or body"}

    try:
        result = await devto.publish_article(
            title=title,
            body_markdown=body,
            tags=post.devto_tags or ["ai", "machinelearning"],
            cover_image_url=post.image_public_url or "",
            published=True,
        )
        return result
    except Exception as e:
        log.error("devto_publish_error", error=str(e))
        return {"error": str(e)}
