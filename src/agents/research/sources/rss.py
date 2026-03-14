"""RSS feed parser for tech news sources."""

import asyncio
from functools import partial
from datetime import datetime, timedelta

import feedparser

AI_RSS_FEEDS = {
    "techcrunch_ai": "https://techcrunch.com/category/artificial-intelligence/feed/",
    "venturebeat_ai": "https://venturebeat.com/category/ai/feed/",
    "mit_tech_review": "https://www.technologyreview.com/feed/",
    "the_verge_ai": "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "ars_technica_ai": "https://feeds.arstechnica.com/arstechnica/technology-lab",
}


def _parse_feed_sync(feed_url: str, feed_name: str, max_items: int = 10) -> list[dict]:
    """Parse a single RSS feed synchronously."""
    feed = feedparser.parse(feed_url)
    items = []

    for entry in feed.entries[:max_items]:
        published = ""
        if hasattr(entry, "published_parsed") and entry.published_parsed:
            try:
                published = datetime(*entry.published_parsed[:6]).isoformat()
            except Exception:
                pass

        items.append({
            "title": entry.get("title", ""),
            "summary": entry.get("summary", "")[:500],
            "url": entry.get("link", ""),
            "published": published,
            "feed_name": feed_name,
            "author": entry.get("author", ""),
            "tags": [t.get("term", "") for t in entry.get("tags", [])],
            "source": "rss",
        })

    return items


async def fetch_feed(feed_url: str, feed_name: str, max_items: int = 10) -> list[dict]:
    """Async wrapper: parse a single RSS feed."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        None, partial(_parse_feed_sync, feed_url, feed_name, max_items)
    )


async def fetch_all_ai_feeds(max_items_per_feed: int = 5) -> list[dict]:
    """Fetch articles from all configured AI RSS feeds concurrently."""
    tasks = [
        fetch_feed(url, name, max_items_per_feed)
        for name, url in AI_RSS_FEEDS.items()
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    all_items = []
    for result in results:
        if isinstance(result, list):
            all_items.extend(result)

    return all_items


async def fetch_startup_news(max_items: int = 10) -> list[dict]:
    """Fetch startup-focused news from relevant feeds."""
    startup_feeds = {
        "techcrunch": "https://techcrunch.com/feed/",
        "venturebeat": "https://venturebeat.com/feed/",
    }
    tasks = [
        fetch_feed(url, name, max_items)
        for name, url in startup_feeds.items()
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    all_items = []
    for result in results:
        if isinstance(result, list):
            all_items.extend(result)

    return all_items
