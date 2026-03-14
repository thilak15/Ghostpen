"""SEO / Viral Optimizer Agent: optimizes posts for engagement and discoverability."""

import json
import structlog

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage

from src.config import settings
from src.agents.seo.hashtags import get_base_hashtags

log = structlog.get_logger()

SEO_SYSTEM_PROMPT = """You are an expert social media SEO optimizer specializing in AI/tech content. 
Your job is to optimize posts for maximum engagement and discoverability.

Given the original content, optimize it by:

1. HASHTAGS (Instagram): Generate 25-30 relevant hashtags mixing:
   - 5 high-volume general tags (>1M posts)
   - 10 mid-volume niche tags (100K-1M posts)  
   - 10 specific/long-tail tags (<100K posts)
   - Include the base hashtags provided

2. INSTAGRAM CAPTION: Optimize the caption for engagement:
   - Ensure the first line is a strong hook (people only see first 2 lines before "more")
   - Add line breaks for readability
   - Place hashtags at the end, separated by dots
   - Add a clear call-to-action (save, share, comment)

3. DEV.TO TITLE: Optimize for click-through:
   - Must be specific and promise clear value
   - Under 100 characters
   - Include a relevant keyword near the start

4. DEV.TO BODY: Light optimization:
   - Ensure the first paragraph hooks the reader
   - Add a TL;DR at the top if the article is long
   - Suggest where to add bold/emphasis for scanability

Output ONLY this JSON:
{
    "hashtags": ["#tag1", "#tag2", ...],
    "optimized_instagram_caption": "<optimized caption with hashtags at end>",
    "optimized_devto_title": "<optimized title>",
    "optimized_devto_body": "<optimized article body>",
    "suggested_posting_time": "<suggested time like '9:00 AM EST' based on content type>"
}"""


def _get_llm() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=settings.gemini_api_key,
        temperature=0.5,
    )


async def optimize_content(
    category: str,
    instagram_caption: str,
    devto_title: str,
    devto_body: str,
    topic: str,
) -> dict:
    """Optimize content for SEO and virality."""
    log.info("optimizing_content", category=category, topic=topic)
    llm = _get_llm()

    base_hashtags = get_base_hashtags(category)

    human_prompt = f"""Content Category: {category}
Topic: {topic}

INSTAGRAM CAPTION (original):
{instagram_caption}

DEV.TO TITLE (original):
{devto_title}

DEV.TO BODY (original):
{devto_body[:3000]}

BASE HASHTAGS to include:
{', '.join(base_hashtags)}

Optimize this content for maximum engagement. Return ONLY the JSON."""

    response = await llm.ainvoke([
        SystemMessage(content=SEO_SYSTEM_PROMPT),
        HumanMessage(content=human_prompt),
    ])

    result = _parse_json_response(response.content, {
        "hashtags": base_hashtags,
        "optimized_instagram_caption": instagram_caption,
        "optimized_devto_title": devto_title,
        "optimized_devto_body": devto_body,
        "suggested_posting_time": "9:00 AM EST",
    })

    if len(result.get("hashtags", [])) < 10:
        result["hashtags"] = list(set(result.get("hashtags", []) + base_hashtags))

    log.info("optimization_complete", hashtag_count=len(result.get("hashtags", [])))
    return result


def _parse_json_response(text: str, fallback: dict) -> dict:
    try:
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1].rsplit("```", 1)[0]
        return json.loads(cleaned)
    except (json.JSONDecodeError, IndexError, ValueError):
        log.error("failed_to_parse_seo_json", text=text[:200])
        return fallback
