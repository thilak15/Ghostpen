"""Google Trends client via pytrends for discovering trending AI topics."""

import asyncio
from functools import partial

from pytrends.request import TrendReq


def _fetch_trending_ai_sync(keywords: list[str] | None = None) -> dict:
    """Synchronous wrapper for pytrends (it doesn't support async)."""
    pytrends = TrendReq(hl="en-US", tz=360)
    kw_list = keywords or ["artificial intelligence", "machine learning", "LLM", "GPT", "AI agent"]

    results = {"interest_over_time": {}, "related_queries": {}, "trending_searches": []}

    try:
        pytrends.build_payload(kw_list[:5], cat=0, timeframe="now 7-d")
        iot = pytrends.interest_over_time()
        if not iot.empty:
            results["interest_over_time"] = {
                col: int(iot[col].iloc[-1]) for col in iot.columns if col != "isPartial"
            }
    except Exception:
        pass

    try:
        related = pytrends.related_queries()
        for kw, data in related.items():
            top = data.get("top")
            rising = data.get("rising")
            results["related_queries"][kw] = {
                "top": top.head(5).to_dict("records") if top is not None and not top.empty else [],
                "rising": rising.head(5).to_dict("records") if rising is not None and not rising.empty else [],
            }
    except Exception:
        pass

    try:
        trending = pytrends.trending_searches(pn="united_states")
        results["trending_searches"] = trending[0].tolist()[:20]
    except Exception:
        pass

    return results


async def fetch_trending_ai_topics(keywords: list[str] | None = None) -> dict:
    """Async wrapper: fetch trending AI topics from Google Trends."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, partial(_fetch_trending_ai_sync, keywords))


async def get_ai_trend_summary() -> list[dict]:
    """Get a summarized list of trending AI-related queries."""
    data = await fetch_trending_ai_topics()
    topics = []

    for kw, queries in data.get("related_queries", {}).items():
        for item in queries.get("rising", []):
            topics.append({
                "query": item.get("query", ""),
                "value": item.get("value", 0),
                "parent_keyword": kw,
                "type": "rising",
                "source": "google_trends",
            })
        for item in queries.get("top", []):
            topics.append({
                "query": item.get("query", ""),
                "value": item.get("value", 0),
                "parent_keyword": kw,
                "type": "top",
                "source": "google_trends",
            })

    topics.sort(key=lambda x: x["value"], reverse=True)
    return topics[:15]
