"""Reddit API client via PRAW for trending AI discussions."""

import asyncio
from functools import partial

import praw

AI_SUBREDDITS = [
    "MachineLearning",
    "artificial",
    "LocalLLaMA",
    "singularity",
    "deeplearning",
    "ChatGPT",
]


def _fetch_reddit_sync(
    client_id: str,
    client_secret: str,
    user_agent: str,
    subreddits: list[str] | None = None,
    limit: int = 10,
    time_filter: str = "day",
) -> list[dict]:
    """Synchronous PRAW call to fetch top AI posts."""
    reddit = praw.Reddit(
        client_id=client_id,
        client_secret=client_secret,
        user_agent=user_agent,
    )

    subs = subreddits or AI_SUBREDDITS
    posts = []

    for sub_name in subs:
        try:
            subreddit = reddit.subreddit(sub_name)
            for submission in subreddit.top(time_filter=time_filter, limit=limit):
                posts.append({
                    "title": submission.title,
                    "url": f"https://reddit.com{submission.permalink}",
                    "score": submission.score,
                    "num_comments": submission.num_comments,
                    "subreddit": sub_name,
                    "selftext": (submission.selftext or "")[:500],
                    "created_utc": submission.created_utc,
                    "link_url": submission.url if not submission.is_self else "",
                    "source": "reddit",
                })
        except Exception:
            continue

    posts.sort(key=lambda x: x["score"], reverse=True)
    return posts


async def fetch_trending_ai_posts(
    client_id: str,
    client_secret: str,
    user_agent: str,
    subreddits: list[str] | None = None,
    limit: int = 5,
    time_filter: str = "day",
) -> list[dict]:
    """Async wrapper: fetch trending AI posts from Reddit."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        None,
        partial(
            _fetch_reddit_sync,
            client_id, client_secret, user_agent,
            subreddits, limit, time_filter,
        ),
    )
