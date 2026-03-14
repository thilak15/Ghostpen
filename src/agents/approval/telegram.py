"""Telegram Bot client for sending approval requests and handling responses."""

import io
import structlog
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup

from src.config import settings

log = structlog.get_logger()


def _get_bot() -> Bot:
    return Bot(token=settings.telegram_bot_token)


async def send_approval_request(
    post_id: int,
    category: str,
    topic: str,
    instagram_caption: str,
    devto_title: str,
    image_bytes: bytes | None = None,
) -> int | None:
    """Send a post preview to Telegram with Approve/Reject/Edit buttons.
    
    Returns the Telegram message ID for tracking.
    """
    bot = _get_bot()
    chat_id = settings.telegram_chat_id

    if not chat_id:
        log.error("telegram_chat_id_not_set")
        return None

    from html import escape as html_escape
    preview_text = (
        f"📋 <b>New Post for Approval</b>\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"<b>Category:</b> {html_escape(category.replace('_', ' ').title())}\n"
        f"<b>Topic:</b> {html_escape(topic)}\n\n"
        f"<b>Instagram Caption:</b>\n{html_escape(instagram_caption[:500])}"
        f"{'...' if len(instagram_caption) > 500 else ''}\n\n"
        f"<b>Dev.to Title:</b> {html_escape(devto_title)}\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"Post ID: <code>{post_id}</code>"
    )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Approve", callback_data=f"approve:{post_id}"),
            InlineKeyboardButton("❌ Reject", callback_data=f"reject:{post_id}"),
        ],
        [
            InlineKeyboardButton("✏️ Edit & Approve", callback_data=f"edit:{post_id}"),
            InlineKeyboardButton("👀 Full Preview", callback_data=f"preview:{post_id}"),
        ],
    ])

    try:
        if image_bytes:
            message = await bot.send_photo(
                chat_id=chat_id,
                photo=io.BytesIO(image_bytes),
                caption=preview_text,
                parse_mode="HTML",
                reply_markup=keyboard,
            )
        else:
            message = await bot.send_message(
                chat_id=chat_id,
                text=preview_text,
                parse_mode="HTML",
                reply_markup=keyboard,
            )

        log.info("approval_request_sent", post_id=post_id, message_id=message.message_id)
        return message.message_id

    except Exception as e:
        log.error("telegram_send_failed", error=str(e), post_id=post_id)
        # Retry without markdown if parsing fails
        try:
            plain_text = (
                f"New Post for Approval\n"
                f"Category: {category.replace('_', ' ').title()}\n"
                f"Topic: {topic}\n\n"
                f"Instagram Caption:\n{instagram_caption[:500]}\n\n"
                f"Dev.to Title: {devto_title}\n"
                f"Post ID: {post_id}"
            )
            message = await bot.send_message(
                chat_id=chat_id,
                text=plain_text,
                reply_markup=keyboard,
            )
            return message.message_id
        except Exception as e2:
            log.error("telegram_send_retry_failed", error=str(e2))
            return None


async def send_confirmation(post_id: int, instagram_url: str = "", devto_url: str = ""):
    """Send a confirmation message after a post is published."""
    bot = _get_bot()
    chat_id = settings.telegram_chat_id

    links = []
    if instagram_url:
        links.append(f"Instagram: {instagram_url}")
    if devto_url:
        links.append(f"Dev.to: {devto_url}")

    text = (
        f"✅ Post #{post_id} Published!\n\n"
        + "\n".join(links)
    )

    try:
        await bot.send_message(chat_id=chat_id, text=text)
    except Exception as e:
        log.error("telegram_confirmation_failed", error=str(e))


async def update_message_status(message_id: int, status: str, by: str = ""):
    """Update an approval message to reflect its new status."""
    bot = _get_bot()
    chat_id = settings.telegram_chat_id

    status_emoji = {"approved": "✅", "rejected": "❌", "published": "🚀"}.get(status, "ℹ️")

    try:
        await bot.edit_message_reply_markup(
            chat_id=chat_id,
            message_id=message_id,
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton(f"{status_emoji} {status.title()}{f' by {by}' if by else ''}", callback_data="noop")]
            ]),
        )
    except Exception as e:
        log.warning("telegram_update_failed", error=str(e))


async def send_topic_selection(
    category: str,
    selection_id: int,
    topics: list[dict],
) -> int | None:
    """Send topic candidates to Telegram with numbered selection buttons.

    Returns the Telegram message_id for tracking.
    """
    bot = _get_bot()
    chat_id = settings.telegram_chat_id

    if not chat_id:
        log.error("telegram_chat_id_not_set")
        return None

    from html import escape as html_escape
    category_display = category.replace("_", " ").title()

    lines = [f"📝 <b>Pick a topic for: {html_escape(category_display)}</b>\n"]
    for i, t in enumerate(topics):
        title = html_escape(t.get("title", "Untitled"))
        desc = html_escape(t.get("description", ""))
        lines.append(f"<b>{i + 1}.</b> {title}\n   <i>{desc}</i>\n")

    text = "\n".join(lines)

    buttons = []
    row = []
    for i in range(len(topics)):
        row.append(InlineKeyboardButton(
            f"{i + 1}",
            callback_data=f"topic:{selection_id}:{i}",
        ))
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton("⏭ Auto-pick best", callback_data=f"topic:{selection_id}:skip")])

    keyboard = InlineKeyboardMarkup(buttons)

    try:
        message = await bot.send_message(
            chat_id=chat_id,
            text=text,
            parse_mode="HTML",
            reply_markup=keyboard,
        )
        log.info("topic_selection_sent", selection_id=selection_id, message_id=message.message_id)
        return message.message_id
    except Exception as e:
        log.error("topic_selection_send_failed", error=str(e))
        try:
            plain = f"Pick a topic for: {category_display}\n\n"
            for i, t in enumerate(topics):
                plain += f"{i + 1}. {t.get('title', 'Untitled')}\n   {t.get('description', '')}\n\n"
            message = await bot.send_message(chat_id=chat_id, text=plain, reply_markup=keyboard)
            return message.message_id
        except Exception as e2:
            log.error("topic_selection_send_retry_failed", error=str(e2))
            return None


async def send_status_message(text: str) -> int | None:
    """Send a simple status/acknowledgment message."""
    bot = _get_bot()
    chat_id = settings.telegram_chat_id
    if not chat_id:
        return None
    try:
        message = await bot.send_message(chat_id=chat_id, text=text)
        return message.message_id
    except Exception as e:
        log.error("telegram_status_send_failed", error=str(e))
        return None


def _escape_markdown(text: str) -> str:
    """Escape special characters for Telegram MarkdownV2."""
    special_chars = r"_*[]()~`>#+-=|{}.!"
    escaped = ""
    for char in text:
        if char in special_chars:
            escaped += f"\\{char}"
        else:
            escaped += char
    return escaped
