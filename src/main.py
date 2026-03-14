"""Main entry point: starts the scheduler, Telegram bot polling, and FastAPI server."""

import asyncio
import structlog
from datetime import datetime

import uvicorn
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from telegram.ext import Application as TelegramApp, CallbackQueryHandler, CommandHandler

from src.config import settings
from src.db.database import init_db
from src.db.models import ContentCategory
from src.graphs.main_pipeline import run_topic_selection
from src.api.app import app, telegram_callback_handler, handle_post_command

structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.add_log_level,
        structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(settings.log_level),
)

log = structlog.get_logger()

# Schedule: staggered throughout the day so posts aren't all at once.
# Each category runs at a different hour.
CATEGORY_SCHEDULE = {
    ContentCategory.AI_PAPERS: {"hour": 6, "minute": 0},
    ContentCategory.AI_METHODOLOGIES: {"hour": 8, "minute": 0},
    ContentCategory.TRENDING_AI: {"hour": 10, "minute": 0},
    ContentCategory.AI_ARCHITECTURES: {"hour": 12, "minute": 0},
    ContentCategory.SOFTWARE_DEV_AI: {"hour": 14, "minute": 0},
    ContentCategory.AI_STARTUPS: {"hour": 16, "minute": 0},
}


async def scheduled_pipeline_run(category_value: str):
    """Triggered by APScheduler to run topic selection for a category."""
    log.info("scheduled_run_triggered", category=category_value, time=datetime.utcnow().isoformat())
    try:
        result = await run_topic_selection(category_value)
        log.info("scheduled_run_complete", category=category_value, status=result.get("status"))
    except Exception as e:
        log.error("scheduled_run_failed", category=category_value, error=str(e))


def setup_scheduler() -> AsyncIOScheduler:
    """Set up APScheduler with cron jobs for each content category."""
    scheduler = AsyncIOScheduler(timezone=settings.posting_timezone)

    for category, time_config in CATEGORY_SCHEDULE.items():
        scheduler.add_job(
            scheduled_pipeline_run,
            trigger=CronTrigger(
                hour=time_config["hour"],
                minute=time_config["minute"],
            ),
            args=[category.value],
            id=f"pipeline_{category.value}",
            name=f"Content pipeline: {category.value}",
            replace_existing=True,
        )
        log.info(
            "scheduled_job",
            category=category.value,
            hour=time_config["hour"],
            minute=time_config["minute"],
        )

    return scheduler


async def run_telegram_polling():
    """Run Telegram bot in polling mode (alternative to webhook)."""
    if not settings.telegram_bot_token:
        log.warning("telegram_bot_token_not_set_skipping_polling")
        return

    telegram_app = TelegramApp.builder().token(settings.telegram_bot_token).build()
    telegram_app.add_handler(CallbackQueryHandler(telegram_callback_handler))
    telegram_app.add_handler(CommandHandler("post", handle_post_command))

    log.info("starting_telegram_polling")
    await telegram_app.initialize()
    await telegram_app.start()
    await telegram_app.updater.start_polling(drop_pending_updates=True)

    try:
        while True:
            await asyncio.sleep(1)
    except asyncio.CancelledError:
        await telegram_app.updater.stop()
        await telegram_app.stop()
        await telegram_app.shutdown()


async def main():
    """Start all services."""
    await init_db()
    log.info("database_initialized")

    scheduler = setup_scheduler()
    scheduler.start()
    log.info("scheduler_started", job_count=len(scheduler.get_jobs()))

    # Run Telegram polling and FastAPI server concurrently
    telegram_task = asyncio.create_task(run_telegram_polling())

    config = uvicorn.Config(
        app=app,
        host="0.0.0.0",
        port=8080,
        log_level=settings.log_level.lower(),
    )
    server = uvicorn.Server(config)

    try:
        await server.serve()
    finally:
        telegram_task.cancel()
        scheduler.shutdown(wait=False)
        log.info("shutdown_complete")


if __name__ == "__main__":
    asyncio.run(main())
