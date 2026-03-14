"""FastAPI application: approval webhooks, dashboard, and Telegram webhook."""

import asyncio
import structlog
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Query
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from telegram import Update, Bot
from telegram.ext import (
    Application as TelegramApp, CallbackQueryHandler,
    CommandHandler, MessageHandler, ContextTypes, filters,
)

from src.config import settings
from src.db.database import init_db, get_posts_by_status, get_recent_posts, get_post
from src.db.models import PostStatus
from src.agents.approval.agent import handle_approval
from src.graphs.main_pipeline import (
    run_publish_pipeline, run_content_pipeline,
    run_topic_selection, run_generation_from_selection,
    run_custom_topic_pipeline, run_rejection_regeneration,
)
from src.db.models import ContentCategory

REGENERATION_SCORE_THRESHOLD = 7

log = structlog.get_logger()

telegram_app: TelegramApp | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events."""
    await init_db()
    log.info("database_initialized")

    global telegram_app
    if settings.telegram_bot_token:
        telegram_app = TelegramApp.builder().token(settings.telegram_bot_token).build()
        telegram_app.add_handler(CallbackQueryHandler(telegram_callback_handler))
        telegram_app.add_handler(CommandHandler("post", handle_post_command))
        await telegram_app.initialize()
        log.info("telegram_bot_initialized")

    yield

    if telegram_app:
        await telegram_app.shutdown()


app = FastAPI(
    title="AI Social Media Poster",
    description="Multi-agent AI system for automated social media content",
    version="1.0.0",
    lifespan=lifespan,
)

templates = Jinja2Templates(directory="src/api/templates")


# ─── Telegram Callback Handler ────────────────────────────────────


async def telegram_callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle Telegram inline button presses (approve/reject/edit/preview/topic selection)."""
    query = update.callback_query
    await query.answer()

    data = query.data
    if not data or data == "noop":
        return

    parts = data.split(":")

    # ── Topic selection: topic:{selection_id}:{index_or_skip} ──
    if parts[0] == "topic" and len(parts) == 3:
        await _handle_topic_selection(query, context, parts[1], parts[2])
        return

    # ── Post approval: {action}:{post_id} ──
    if len(parts) != 2:
        return

    action, post_id_str = parts
    try:
        post_id = int(post_id_str)
    except ValueError:
        return

    if action in ("approve", "reject"):
        user = query.from_user
        by = user.username or user.first_name or "telegram_user"
        result = await handle_approval(post_id, action, by=by)

        if action == "approve" and not result.get("error"):
            await query.edit_message_reply_markup(reply_markup=None)
            status_text = f"✅ Approved by @{by}. Publishing..."
            try:
                await query.edit_message_caption(caption=status_text)
            except Exception:
                await query.edit_message_text(text=status_text)
            asyncio.create_task(run_publish_pipeline(post_id))

        elif action == "reject":
            await query.edit_message_reply_markup(reply_markup=None)
            post = await get_post(post_id)
            score = post.verification_score if post else None
            should_regen = score is None or score < REGENERATION_SCORE_THRESHOLD
            if should_regen:
                status_text = f"❌ Rejected by @{by} — score was {score}/10, regenerating a better version..."
                try:
                    await query.edit_message_caption(caption=status_text)
                except Exception:
                    await query.edit_message_text(text=status_text)
                asyncio.create_task(run_rejection_regeneration(post_id))
            else:
                status_text = f"❌ Rejected by @{by} (score: {score}/10). No regeneration needed."
                try:
                    await query.edit_message_caption(caption=status_text)
                except Exception:
                    await query.edit_message_text(text=status_text)

    elif action == "preview":
        post = await get_post(post_id)
        if post:
            preview = (
                f"📄 Full Preview - Post #{post_id}\n\n"
                f"📸 Instagram Caption:\n{post.instagram_caption or 'N/A'}\n\n"
                f"📝 Dev.to Title: {post.devto_title or 'N/A'}\n\n"
                f"🏷 Hashtags: {' '.join(post.hashtags[:10]) if post.hashtags else 'None'}\n\n"
                f"🔗 Sources: {', '.join(post.source_urls[:3]) if post.source_urls else 'None'}"
            )
            await context.bot.send_message(
                chat_id=query.message.chat_id,
                text=preview[:4000],
            )

    elif action == "edit":
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text=f"✏️ Edit mode for Post #{post_id}.\n"
                 f"Please reply with your edit instructions, then use the dashboard "
                 f"at http://localhost:8080/dashboard to approve after editing.",
        )


async def _handle_topic_selection(query, context, selection_id_str: str, index_str: str):
    """Handle topic selection button press."""
    try:
        selection_id = int(selection_id_str)
    except ValueError:
        return

    selected_index = 0 if index_str == "skip" else int(index_str)

    user = query.from_user
    by = user.username or user.first_name or "user"

    await query.edit_message_reply_markup(reply_markup=None)

    from src.db.database import get_topic_selection
    ts = await get_topic_selection(selection_id)
    if not ts:
        await context.bot.send_message(
            chat_id=query.message.chat_id,
            text="⚠️ Topic selection expired or not found.",
        )
        return

    candidates = ts.candidates or []
    if index_str == "skip":
        topic_name = candidates[0].get("title", "top-ranked") if candidates else "auto"
        label = f"⏭ Auto-picked: {topic_name}"
    else:
        topic_name = candidates[selected_index].get("title", f"#{selected_index + 1}") if selected_index < len(candidates) else f"#{selected_index + 1}"
        label = f"✅ Selected by @{by}: {topic_name}"

    try:
        await query.edit_message_text(
            text=query.message.text + f"\n\n{label}",
            parse_mode=None,
        )
    except Exception:
        pass

    await context.bot.send_message(
        chat_id=query.message.chat_id,
        text=f"🔄 Generating post for: {topic_name}...\nThis takes ~2 minutes.",
    )

    asyncio.create_task(run_generation_from_selection(selection_id, selected_index))


async def handle_post_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /post command: /post <category> <topic description>"""
    if not update.message or not update.message.text:
        return

    text = update.message.text.strip()
    if not text.startswith("/post"):
        return

    parts = text.split(None, 2)
    if len(parts) < 3:
        valid_cats = [c.value for c in ContentCategory]
        await update.message.reply_text(
            f"Usage: /post <category> <topic>\n\n"
            f"Categories:\n" + "\n".join(f"  - {c}" for c in valid_cats) +
            f"\n\nExample:\n/post ai_papers Mixture of Experts scaling laws"
        )
        return

    category = parts[1].lower()
    user_topic = parts[2]

    valid_cats = [c.value for c in ContentCategory]
    if category not in valid_cats:
        await update.message.reply_text(
            f"❌ Invalid category: {category}\n\nValid categories:\n" +
            "\n".join(f"  - {c}" for c in valid_cats)
        )
        return

    await update.message.reply_text(
        f"🔍 Researching: {user_topic}\n"
        f"Category: {category.replace('_', ' ').title()}\n\n"
        f"I'll research this topic and generate a post. This takes ~3 minutes."
    )

    asyncio.create_task(run_custom_topic_pipeline(category, user_topic))


# ─── Telegram Webhook Endpoint ────────────────────────────────────


@app.post("/webhook/telegram")
async def telegram_webhook(request: Request):
    """Process incoming Telegram updates via webhook."""
    if not telegram_app:
        return JSONResponse({"error": "Telegram not configured"}, status_code=503)

    data = await request.json()
    update = Update.de_json(data, telegram_app.bot)
    await telegram_app.process_update(update)
    return JSONResponse({"ok": True})


# ─── Approval API Endpoints ───────────────────────────────────────


@app.get("/api/approve/{post_id}")
async def approve_post_via_link(post_id: int, action: str = Query(...)):
    """Approve or reject a post via email link."""
    if action not in ("approve", "reject"):
        return JSONResponse({"error": "action must be 'approve' or 'reject'"}, status_code=400)

    result = await handle_approval(post_id, action, by="email_link")

    if result.get("error"):
        return JSONResponse(result, status_code=400)

    if action == "approve":
        asyncio.create_task(run_publish_pipeline(post_id))
    elif action == "reject":
        post = await get_post(post_id)
        score = post.verification_score if post else None
        if score is None or score < REGENERATION_SCORE_THRESHOLD:
            asyncio.create_task(run_rejection_regeneration(post_id))

    return RedirectResponse(url=f"/dashboard?flash={action}d+post+{post_id}", status_code=303)


@app.post("/api/approve/{post_id}")
async def approve_post_api(post_id: int, request: Request):
    """Approve or reject via JSON API."""
    body = await request.json()
    action = body.get("action", "")
    by = body.get("by", "api")

    if action not in ("approve", "reject"):
        return JSONResponse({"error": "action must be 'approve' or 'reject'"}, status_code=400)

    result = await handle_approval(post_id, action, by=by)

    if result.get("error"):
        return JSONResponse(result, status_code=400)

    if action == "approve":
        asyncio.create_task(run_publish_pipeline(post_id))
    elif action == "reject":
        post = await get_post(post_id)
        score = post.verification_score if post else None
        if score is None or score < REGENERATION_SCORE_THRESHOLD:
            result["regenerating"] = True
            asyncio.create_task(run_rejection_regeneration(post_id))
        else:
            result["regenerating"] = False

    return JSONResponse(result)


# ─── Dashboard Endpoints ──────────────────────────────────────────


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request, flash: str = ""):
    """Render the approval dashboard."""
    pending = await get_posts_by_status(PostStatus.PENDING_APPROVAL)
    approved = await get_posts_by_status(PostStatus.APPROVED)
    published = await get_posts_by_status(PostStatus.PUBLISHED)
    rejected = await get_posts_by_status(PostStatus.REJECTED)

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "pending": pending,
        "approved": approved,
        "published": published,
        "rejected": rejected,
        "flash": flash.replace("+", " ") if flash else "",
    })


@app.get("/api/posts")
async def list_posts(status: str = ""):
    """List posts, optionally filtered by status."""
    if status:
        try:
            post_status = PostStatus(status)
            posts = await get_posts_by_status(post_status)
        except ValueError:
            return JSONResponse({"error": f"Invalid status: {status}"}, status_code=400)
    else:
        posts = await get_recent_posts(limit=50)

    return JSONResponse([
        {
            "id": p.id,
            "category": p.category.value,
            "status": p.status.value,
            "topic": p.topic,
            "created_at": p.created_at.isoformat() if p.created_at else "",
            "instagram_post_url": p.instagram_post_url or "",
            "devto_article_url": p.devto_article_url or "",
        }
        for p in posts
    ])


# ─── Manual Trigger ────────────────────────────────────────────────


@app.post("/api/trigger/{category}")
async def trigger_pipeline(category: str, mode: str = "select"):
    """Manually trigger the pipeline. mode='select' sends topic choices, mode='auto' picks automatically."""
    valid = [c.value for c in ContentCategory]
    if category not in valid:
        return JSONResponse({"error": f"Invalid category. Must be one of: {valid}"}, status_code=400)

    if mode == "auto":
        asyncio.create_task(run_content_pipeline(category))
        return JSONResponse({"status": "triggered", "category": category, "mode": "auto", "message": "Auto-picking topic and generating. Check Telegram for approval."})
    else:
        asyncio.create_task(run_topic_selection(category))
        return JSONResponse({"status": "triggered", "category": category, "mode": "select", "message": "Researching topics. Check Telegram to pick one."})


# ─── Health Check ─────────────────────────────────────────────────


@app.get("/health")
async def health():
    return {"status": "ok", "service": "ai-social-media-poster"}
