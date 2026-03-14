"""LangGraph Research Agent that runs 6 parallel category-specific research tasks."""

import asyncio
import json
import re
import structlog

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage

from src.config import settings
from src.db.models import ContentCategory
from src.agents.research.sources import (
    arxiv, huggingface, semantic_scholar,
    google_trends, reddit, hackernews,
    rss, product_hunt, papers_with_code,
)

log = structlog.get_logger()

CATEGORY_RESEARCH_MAP = {
    ContentCategory.AI_PAPERS: "_research_ai_papers",
    ContentCategory.AI_METHODOLOGIES: "_research_ai_methodologies",
    ContentCategory.TRENDING_AI: "_research_trending_ai",
    ContentCategory.AI_ARCHITECTURES: "_research_ai_architectures",
    ContentCategory.SOFTWARE_DEV_AI: "_research_software_dev_ai",
    ContentCategory.AI_STARTUPS: "_research_ai_startups",
}


def _get_llm() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=settings.gemini_api_key,
        temperature=0.3,
        max_output_tokens=8192,
    )


async def research_category(category: ContentCategory) -> dict:
    """Run research for a specific content category and return a structured brief."""
    func_name = CATEGORY_RESEARCH_MAP[category]
    func = globals()[func_name]

    log.info("researching_category", category=category.value)
    raw_data = await func()

    brief = await _synthesize_brief(category, raw_data)
    log.info("research_complete", category=category.value, topic=brief.get("topic", ""))
    return brief


async def research_topic_candidates(category: ContentCategory) -> tuple[list[dict], dict]:
    """Run research and return 3-5 topic candidates (not full briefs) + raw_data.

    Returns:
        (candidates, raw_data) where candidates is a list of
        {"title": str, "description": str, "source_url": str}
    """
    func_name = CATEGORY_RESEARCH_MAP[category]
    func = globals()[func_name]

    log.info("researching_topic_candidates", category=category.value)
    raw_data = await func()
    candidates = await _synthesize_topic_candidates(category, raw_data)
    log.info("topic_candidates_ready", category=category.value, count=len(candidates))
    return candidates, raw_data


async def synthesize_brief_for_topic(
    category: ContentCategory, raw_data: dict, selected_topic: dict
) -> dict:
    """Generate a full research brief focused on a specific selected topic."""
    llm = _get_llm()
    data_summary = _format_raw_data(raw_data)

    system_prompt = """You are a senior AI research analyst. You are given raw research data and a
specific topic that was selected by a human editor. Generate a COMPREHENSIVE research brief
focused ONLY on that selected topic.

You MUST output valid JSON with exactly these fields:
{
    "category": "<category name>",
    "topic": "<the selected topic title>",
    "summary": "<4-6 sentence summary covering: what it is, who made it, what it achieves, and why it matters. Include specific numbers.>",
    "key_points": [
        "<point 1: the core technical contribution>",
        "<point 2: quantitative results with exact numbers>",
        "<point 3: comparison with prior work>",
        "<point 4: practical implications>",
        "<point 5: limitations or caveats>",
        "<point 6: authors, institution, and publication venue/date>",
        "<point 7: additional technical details>"
    ],
    "technical_details": "<200-400 word technical explanation>",
    "metrics": {"<metric_name>": "<value>"},
    "source_urls": ["<url1>", "<url2>"],
    "significance": "<2-3 sentences on why this matters>"
}

CRITICAL RULES:
- Focus ONLY on the selected topic — do not pick a different one
- Extract EVERY number, metric, and benchmark related to this topic from the raw data
- Do NOT fabricate any information not present in the raw data
- If the raw data lacks detail on this topic, acknowledge gaps honestly"""

    human_prompt = f"""Category: {category.value}
Selected Topic: {selected_topic.get('title', '')}
Topic Description: {selected_topic.get('description', '')}
Source URL: {selected_topic.get('source_url', '')}

Raw research data:
{data_summary}

Generate a comprehensive brief focused on the selected topic. Return ONLY the JSON object."""

    response = await llm.ainvoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=human_prompt),
    ])

    brief = _parse_llm_json(response.content, fallback={
        "category": category.value,
        "topic": selected_topic.get("title", "Unknown"),
        "summary": selected_topic.get("description", ""),
        "key_points": [],
        "source_urls": [selected_topic.get("source_url", "")],
    })
    brief["category"] = category.value
    brief["raw_data"] = raw_data
    return brief


async def research_custom_topic(category: ContentCategory, user_topic: str) -> dict:
    """Research a user-specified topic by querying sources with the user's query."""
    log.info("researching_custom_topic", category=category.value, topic=user_topic)

    raw_data = await _research_custom_sources(category, user_topic)
    brief = await _synthesize_brief_for_custom_topic(category, raw_data, user_topic)
    log.info("custom_research_complete", category=category.value, topic=brief.get("topic", ""))
    return brief


async def research_all_categories() -> list[dict]:
    """Run research for all 6 categories in parallel."""
    tasks = [research_category(cat) for cat in ContentCategory]
    return await asyncio.gather(*tasks, return_exceptions=True)


async def _research_ai_papers() -> dict:
    """Fetch latest AI papers from multiple sources."""
    arxiv_papers, hf_papers, ss_papers = await asyncio.gather(
        arxiv.fetch_recent_papers(query="deep learning OR large language model", max_results=10),
        huggingface.fetch_daily_papers(limit=10),
        semantic_scholar.get_trending_papers(topic="large language model", limit=10),
        return_exceptions=True,
    )

    return {
        "arxiv": arxiv_papers if isinstance(arxiv_papers, list) else [],
        "huggingface": hf_papers if isinstance(hf_papers, list) else [],
        "semantic_scholar": ss_papers if isinstance(ss_papers, list) else [],
    }


async def _research_ai_methodologies() -> dict:
    """Fetch latest AI methodologies and techniques."""
    arxiv_methods, pwc_papers, pwc_methods, hf_models = await asyncio.gather(
        arxiv.fetch_papers_by_topic("novel method OR new technique OR methodology", max_results=10),
        papers_with_code.fetch_trending_papers(limit=10),
        papers_with_code.fetch_methods(query="attention mechanism", limit=10),
        huggingface.fetch_trending_models(limit=5),
        return_exceptions=True,
    )

    return {
        "arxiv": arxiv_methods if isinstance(arxiv_methods, list) else [],
        "papers_with_code": pwc_papers if isinstance(pwc_papers, list) else [],
        "methods": pwc_methods if isinstance(pwc_methods, list) else [],
        "trending_models": hf_models if isinstance(hf_models, list) else [],
    }


async def _research_trending_ai() -> dict:
    """Fetch trending/viral AI topics from community sources."""
    trends, reddit_posts, hn_stories = await asyncio.gather(
        google_trends.get_ai_trend_summary(),
        _safe_reddit_fetch(),
        hackernews.fetch_top_ai_stories(hours_back=24, limit=10),
        return_exceptions=True,
    )

    return {
        "google_trends": trends if isinstance(trends, list) else [],
        "reddit": reddit_posts if isinstance(reddit_posts, list) else [],
        "hackernews": hn_stories if isinstance(hn_stories, list) else [],
    }


async def _research_ai_architectures() -> dict:
    """Fetch papers about AI architectures and system design."""
    arch_papers, ss_papers, pwc_methods = await asyncio.gather(
        arxiv.fetch_papers_by_topic("neural architecture OR model architecture OR system design", max_results=10),
        semantic_scholar.search_papers("AI architecture design efficient", limit=10),
        papers_with_code.fetch_methods(query="architecture", limit=10),
        return_exceptions=True,
    )

    return {
        "arxiv": arch_papers if isinstance(arch_papers, list) else [],
        "semantic_scholar": ss_papers if isinstance(ss_papers, list) else [],
        "methods": pwc_methods if isinstance(pwc_methods, list) else [],
    }


async def _research_software_dev_ai() -> dict:
    """Fetch content about AI in software development."""
    hn_stories, rss_articles, reddit_posts = await asyncio.gather(
        hackernews.fetch_top_ai_stories(query="AI coding OR AI developer OR copilot", hours_back=48, limit=10),
        rss.fetch_all_ai_feeds(max_items_per_feed=5),
        _safe_reddit_fetch(subreddits=["programming", "ExperiencedDevs", "MachineLearning"]),
        return_exceptions=True,
    )

    return {
        "hackernews": hn_stories if isinstance(hn_stories, list) else [],
        "rss": rss_articles if isinstance(rss_articles, list) else [],
        "reddit": reddit_posts if isinstance(reddit_posts, list) else [],
    }


async def _research_ai_startups() -> dict:
    """Fetch AI startup and industry trend data."""
    ph_products, rss_articles, hn_stories = await asyncio.gather(
        product_hunt.fetch_trending_ai_products(api_token=settings.product_hunt_api_token, limit=10),
        rss.fetch_startup_news(max_items=10),
        hackernews.fetch_top_ai_stories(query="AI startup OR funding OR launch", hours_back=72, limit=10),
        return_exceptions=True,
    )

    return {
        "product_hunt": ph_products if isinstance(ph_products, list) else [],
        "rss": rss_articles if isinstance(rss_articles, list) else [],
        "hackernews": hn_stories if isinstance(hn_stories, list) else [],
    }


async def _safe_reddit_fetch(subreddits: list[str] | None = None) -> list[dict]:
    """Fetch Reddit posts with graceful fallback if credentials missing."""
    if not settings.reddit_client_id or not settings.reddit_client_secret:
        return []
    return await reddit.fetch_trending_ai_posts(
        client_id=settings.reddit_client_id,
        client_secret=settings.reddit_client_secret,
        user_agent=settings.reddit_user_agent,
        subreddits=subreddits,
        limit=5,
    )


async def _synthesize_topic_candidates(category: ContentCategory, raw_data: dict) -> list[dict]:
    """Use Gemini to pick 3-5 distinct topic candidates from raw research data."""
    llm = _get_llm()
    data_summary = _format_raw_data(raw_data)

    system_prompt = """You are a senior AI research analyst. Given raw data from multiple sources,
identify the 3-5 BEST, most interesting, and most distinct topics that could each become a
standalone social media post.

You MUST output a valid JSON array of objects. Each object has:
{
    "title": "<specific topic title — name the paper, tool, company, or event>",
    "description": "<one-sentence description explaining what it is and why it's interesting>",
    "source_url": "<primary URL for this topic from the raw data>"
}

CRITICAL RULES:
- Pick 3-5 topics (prefer 5 if the data supports it, minimum 3)
- Each topic must be SPECIFIC — a named paper, tool, product, or event
- Topics must be DISTINCT from each other — don't pick variations of the same thing
- Rank by interestingness: most compelling topic first
- source_url must be a real URL from the raw data, not fabricated
- description must be exactly ONE sentence, max 120 characters"""

    human_prompt = f"""Category: {category.value}

Raw research data:
{data_summary}

Return ONLY the JSON array of topic candidates."""

    response = await llm.ainvoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=human_prompt),
    ])

    text = response.content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*\n?", "", text)
        text = re.sub(r"\n?```\s*$", "", text)

    try:
        candidates = json.loads(text)
        if isinstance(candidates, list) and len(candidates) > 0:
            return candidates[:5]
    except (json.JSONDecodeError, ValueError):
        pass

    array_match = re.search(r"\[[\s\S]*\]", text)
    if array_match:
        try:
            candidates = json.loads(array_match.group())
            if isinstance(candidates, list) and len(candidates) > 0:
                return candidates[:5]
        except (json.JSONDecodeError, ValueError):
            pass

    log.error("failed_to_parse_topic_candidates", response=text[:300])
    return [{"title": f"Latest in {category.value.replace('_', ' ').title()}", "description": "Auto-selected topic", "source_url": ""}]


async def _research_custom_sources(category: ContentCategory, query: str) -> dict:
    """Run targeted research using the user's query as the search term."""
    if category in (ContentCategory.AI_PAPERS, ContentCategory.AI_METHODOLOGIES, ContentCategory.AI_ARCHITECTURES):
        arxiv_results, ss_results, hf_papers = await asyncio.gather(
            arxiv.fetch_papers_by_topic(query, max_results=10),
            semantic_scholar.search_papers(query, limit=10),
            huggingface.fetch_daily_papers(limit=10),
            return_exceptions=True,
        )
        return {
            "arxiv": arxiv_results if isinstance(arxiv_results, list) else [],
            "semantic_scholar": ss_results if isinstance(ss_results, list) else [],
            "huggingface": hf_papers if isinstance(hf_papers, list) else [],
        }

    elif category == ContentCategory.TRENDING_AI:
        hn_stories, reddit_posts = await asyncio.gather(
            hackernews.fetch_top_ai_stories(query=query, hours_back=72, limit=10),
            _safe_reddit_fetch(),
            return_exceptions=True,
        )
        return {
            "hackernews": hn_stories if isinstance(hn_stories, list) else [],
            "reddit": reddit_posts if isinstance(reddit_posts, list) else [],
        }

    elif category == ContentCategory.SOFTWARE_DEV_AI:
        hn_stories, rss_articles = await asyncio.gather(
            hackernews.fetch_top_ai_stories(query=query, hours_back=72, limit=10),
            rss.fetch_all_ai_feeds(max_items_per_feed=5),
            return_exceptions=True,
        )
        return {
            "hackernews": hn_stories if isinstance(hn_stories, list) else [],
            "rss": rss_articles if isinstance(rss_articles, list) else [],
        }

    elif category == ContentCategory.AI_STARTUPS:
        hn_stories, rss_articles = await asyncio.gather(
            hackernews.fetch_top_ai_stories(query=query, hours_back=72, limit=10),
            rss.fetch_startup_news(max_items=10),
            return_exceptions=True,
        )
        return {
            "hackernews": hn_stories if isinstance(hn_stories, list) else [],
            "rss": rss_articles if isinstance(rss_articles, list) else [],
        }

    return {}


async def _synthesize_brief_for_custom_topic(
    category: ContentCategory, raw_data: dict, user_topic: str
) -> dict:
    """Synthesize a brief focused on a user-specified topic."""
    llm = _get_llm()
    data_summary = _format_raw_data(raw_data)

    system_prompt = """You are a senior AI research analyst. A user has requested a post about a
specific topic. Generate a COMPREHENSIVE research brief about that topic using the available
raw data. If the raw data doesn't cover the topic well, use whatever is available and note
any gaps.

You MUST output valid JSON with exactly these fields:
{
    "category": "<category name>",
    "topic": "<the user's requested topic, refined into a clear title>",
    "summary": "<4-6 sentence summary>",
    "key_points": ["<point 1>", "<point 2>", ...up to 7 points],
    "technical_details": "<200-400 word technical explanation>",
    "metrics": {"<metric_name>": "<value>"},
    "source_urls": ["<url1>", "<url2>"],
    "significance": "<2-3 sentences on why this matters>"
}

Do NOT fabricate information. If the raw data is thin, acknowledge gaps."""

    human_prompt = f"""Category: {category.value}
User's requested topic: {user_topic}

Raw research data:
{data_summary}

Generate a comprehensive brief about the user's topic. Return ONLY the JSON object."""

    response = await llm.ainvoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=human_prompt),
    ])

    brief = _parse_llm_json(response.content, fallback={
        "category": category.value,
        "topic": user_topic,
        "summary": f"Research brief for: {user_topic}",
        "key_points": [],
        "source_urls": [],
    })
    brief["category"] = category.value
    brief["raw_data"] = raw_data
    return brief


def _parse_llm_json(text: str, fallback: dict) -> dict:
    """Parse JSON from LLM response with multiple fallback strategies."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```\s*$", "", cleaned)

    try:
        return json.loads(cleaned)
    except (json.JSONDecodeError, ValueError):
        pass

    json_match = re.search(r"\{[\s\S]*\}", cleaned)
    if json_match:
        try:
            return json.loads(json_match.group())
        except (json.JSONDecodeError, ValueError):
            pass

    log.error("failed_to_parse_llm_json", text=text[:300])
    return fallback


async def _synthesize_brief(category: ContentCategory, raw_data: dict) -> dict:
    """Use Gemini to synthesize raw research data into a structured brief."""
    llm = _get_llm()

    data_summary = _format_raw_data(raw_data)

    system_prompt = """You are a senior AI research analyst. Given raw data from multiple sources, synthesize it into a COMPREHENSIVE research brief that a content writer can use to create deeply technical, detailed posts.

You MUST output valid JSON with exactly these fields:
{
    "category": "<category name>",
    "topic": "<specific topic title — must name a specific paper, method, product, or event>",
    "summary": "<4-6 sentence summary covering: what it is, who made it, what it achieves, and why it matters. Include specific numbers.>",
    "key_points": [
        "<point 1: the core technical contribution — be specific about the method/architecture/approach>",
        "<point 2: quantitative results — benchmarks, metrics, improvements with exact numbers>",
        "<point 3: comparison with prior work — what did this replace/improve and by how much?>",
        "<point 4: practical implications — who can use this and how?>",
        "<point 5: limitations or caveats — what doesn't it solve?>",
        "<point 6: authors, institution, and publication venue/date>",
        "<point 7: any additional technical details — model size, training data, compute requirements, code availability>"
    ],
    "technical_details": "<200-400 word technical explanation: describe the actual method, architecture, or technology in enough detail that an ML engineer would understand the approach without reading the paper. Include training details, model specifications, and algorithmic steps.>",
    "metrics": {
        "<metric_name>": "<value>",
        "<benchmark_name>": "<score vs baseline>"
    },
    "source_urls": ["<url1>", "<url2>", "<url3>"],
    "significance": "<2-3 sentences on why this matters for the field, what it enables, and what the second-order implications are>"
}

CRITICAL RULES:
- Pick the SINGLE most interesting, impactful, and SPECIFIC topic from the data
- NEVER pick a generic topic like "AI Advances" or "New Methods in ML" — always pick a SPECIFIC paper, tool, company, or event
- Extract EVERY number, metric, and benchmark from the raw data and include it
- key_points must contain SPECIFIC facts, not vague statements. "Improved performance" is BAD. "Improved MMLU score from 78.3% to 86.1% (+7.8%)" is GOOD.
- technical_details must explain HOW the thing works, not just WHAT it does
- Do NOT fabricate any information not present in the raw data
- If the raw data is thin, acknowledge gaps honestly — do not pad with generic statements"""

    human_prompt = f"""Category: {category.value}

Raw research data:
{data_summary}

Synthesize this into a research brief. Return ONLY the JSON object, no markdown formatting."""

    response = await llm.ainvoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=human_prompt),
    ])

    brief = _parse_llm_json(response.content, fallback={
        "category": category.value,
        "topic": f"Latest in {category.value.replace('_', ' ').title()}",
        "summary": "Research synthesis failed, using raw data.",
        "key_points": [],
        "source_urls": [],
    })
    brief["category"] = category.value
    brief["raw_data"] = raw_data
    return brief


def _format_raw_data(raw_data: dict) -> str:
    """Format raw research data into a readable string for the LLM."""
    parts = []
    for source_name, items in raw_data.items():
        if not items:
            continue
        parts.append(f"\n--- {source_name.upper()} ---")
        if isinstance(items, list):
            for i, item in enumerate(items[:10]):
                if isinstance(item, dict):
                    title = item.get("title") or item.get("name") or item.get("query", "")
                    summary = item.get("summary") or item.get("abstract") or item.get("tagline") or item.get("selftext", "")
                    url = item.get("url", "")
                    authors = item.get("authors", "")
                    score = item.get("score", "")
                    date = item.get("published", "") or item.get("date", "") or item.get("created", "")
                    parts.append(f"{i+1}. {title}")
                    if authors:
                        parts.append(f"   Authors: {authors}")
                    if date:
                        parts.append(f"   Date: {date}")
                    if summary:
                        parts.append(f"   {summary[:500]}")
                    if score:
                        parts.append(f"   Score/Engagement: {score}")
                    if url:
                        parts.append(f"   URL: {url}")
        elif isinstance(items, dict):
            for k, v in items.items():
                parts.append(f"  {k}: {v}")

    return "\n".join(parts) if parts else "No data available."
