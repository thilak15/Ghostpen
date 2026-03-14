"""Approval Agent: sends posts for human review via Telegram and email."""

import structlog

from src.config import settings
from src.db.database import update_post_status, get_post
from src.db.models import PostStatus
from src.agents.approval.telegram import send_approval_request, send_confirmation, update_message_status
from src.agents.approval.email_client import send_approval_email

log = structlog.get_logger()


async def request_approval(
    post_id: int,
    category: str,
    topic: str,
    instagram_caption: str,
    devto_title: str,
    devto_body: str = "",
    image_bytes: bytes | None = None,
    image_url: str = "",
) -> bool:
    """Send approval request via both Telegram and email.
    
    Returns True if at least one notification was sent successfully.
    """
    log.info("requesting_approval", post_id=post_id, category=category)
    sent = False

    # Telegram notification
    if settings.telegram_bot_token and settings.telegram_chat_id:
        msg_id = await send_approval_request(
            post_id=post_id,
            category=category,
            topic=topic,
            instagram_caption=instagram_caption,
            devto_title=devto_title,
            image_bytes=image_bytes,
        )
        if msg_id:
            await update_post_status(post_id, PostStatus.PENDING_APPROVAL, telegram_message_id=msg_id)
            sent = True

    # Email notification
    if settings.sendgrid_api_key and settings.notification_email:
        email_sent = await send_approval_email(
            post_id=post_id,
            category=category,
            topic=topic,
            instagram_caption=instagram_caption,
            devto_title=devto_title,
            devto_body_preview=devto_body,
            image_url=image_url,
        )
        if email_sent:
            sent = True

    if not sent:
        log.warning("no_approval_channel_configured", post_id=post_id)

    return sent


async def handle_approval(post_id: int, action: str, by: str = "user") -> dict:
    """Handle an approval/rejection action.
    
    Args:
        post_id: The post ID to act on.
        action: "approve" or "reject".
        by: Who performed the action.
    
    Returns:
        Dict with status and post info.
    """
    post = await get_post(post_id)
    if not post:
        return {"error": f"Post {post_id} not found"}

    if post.status != PostStatus.PENDING_APPROVAL:
        return {"error": f"Post {post_id} is not pending approval (status: {post.status.value})"}

    if action == "approve":
        from datetime import datetime
        updated = await update_post_status(
            post_id,
            PostStatus.APPROVED,
            approved_by=by,
            approved_at=datetime.utcnow(),
        )
        log.info("post_approved", post_id=post_id, by=by)

        if post.telegram_message_id:
            await update_message_status(post.telegram_message_id, "approved", by)

        return {"status": "approved", "post_id": post_id}

    elif action == "reject":
        updated = await update_post_status(
            post_id,
            PostStatus.REJECTED,
            approval_note=f"Rejected by {by}",
        )
        log.info("post_rejected", post_id=post_id, by=by)

        if post.telegram_message_id:
            await update_message_status(post.telegram_message_id, "rejected", by)

        return {"status": "rejected", "post_id": post_id}

    return {"error": f"Unknown action: {action}"}


async def notify_published(post_id: int, instagram_url: str = "", devto_url: str = ""):
    """Send confirmation after a post is published."""
    await send_confirmation(post_id, instagram_url, devto_url)
