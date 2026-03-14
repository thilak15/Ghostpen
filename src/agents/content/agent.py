"""Content Generator Agent: takes research briefs and generates platform-specific posts."""

import json
import re
import structlog

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage

from src.config import settings
from src.db.models import ContentCategory
from src.agents.content.prompts import (
    papers, methodologies, trending,
    architectures, software_dev, startups,
)

log = structlog.get_logger()

PROMPT_MAP = {
    ContentCategory.AI_PAPERS: papers,
    ContentCategory.AI_METHODOLOGIES: methodologies,
    ContentCategory.TRENDING_AI: trending,
    ContentCategory.AI_ARCHITECTURES: architectures,
    ContentCategory.SOFTWARE_DEV_AI: software_dev,
    ContentCategory.AI_STARTUPS: startups,
}


def _extract_text(content) -> str:
    """Extract text from LLM response content (handles str, list, or other types)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and "text" in block:
                parts.append(block["text"])
            elif hasattr(block, "text"):
                parts.append(block.text)
            else:
                parts.append(str(block))
        return "\n".join(parts)
    return str(content)


def _get_llm(max_output_tokens: int = 65536) -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=settings.gemini_api_key,
        temperature=0.75,
        max_output_tokens=max_output_tokens,
    )


async def generate_content(category: ContentCategory, research_brief: dict, feedback: str = "") -> dict:
    """Generate both Instagram and Dev.to content from a research brief."""
    log.info("generating_content", category=category.value, has_feedback=bool(feedback))

    instagram_content = await _generate_instagram(category, research_brief, feedback)
    devto_content = await _generate_devto(category, research_brief, feedback)

    return {
        "instagram_caption": instagram_content.get("caption", ""),
        "instagram_carousel_slides": instagram_content.get("carousel_slides", []),
        "image_prompt": instagram_content.get("image_prompt", ""),
        "devto_title": devto_content.get("title", ""),
        "devto_body": devto_content.get("body", ""),
        "devto_tags": devto_content.get("tags", []),
    }


async def _generate_instagram(category: ContentCategory, brief: dict, feedback: str = "") -> dict:
    """Generate Instagram caption and carousel in two steps for reliability."""
    llm = _get_llm(max_output_tokens=16384)
    prompt_module = PROMPT_MAP[category]
    brief_text = _format_brief_for_llm(brief)

    feedback_block = f"\n\n--- VERIFICATION FEEDBACK (fix these issues) ---\n{feedback}\n--- END FEEDBACK ---\n" if feedback else ""

    caption_msg = (
        f"--- RESEARCH BRIEF ---\n{brief_text}\n--- END BRIEF ---\n\n"
        f"{feedback_block}"
        "Write the Instagram caption following the CAPTION STRUCTURE from your system prompt.\n\n"
        "RULES:\n"
        "- 2000-2200 characters long\n"
        "- Follow the exact line-by-line structure from the system prompt\n"
        "- If the brief has SOURCE URLs, you MUST include the primary link in the caption (for papers, repos, tools, tutorials)\n"
        "- Do NOT wrap in JSON — just write the raw caption text directly\n"
        "- Do NOT add any markdown fences around it\n"
        "- Start directly with the hook line"
    )

    caption_response = await llm.ainvoke([
        SystemMessage(content=prompt_module.INSTAGRAM_PROMPT),
        HumanMessage(content=caption_msg),
    ])
    caption_text = _extract_text(caption_response.content).strip()

    slides_msg = (
        f"--- RESEARCH BRIEF ---\n{brief_text}\n--- END BRIEF ---\n\n"
        "Generate the CAROUSEL SLIDES and IMAGE PROMPT as specified in your system prompt.\n\n"
        "Return a JSON object with exactly these fields:\n"
        '{\n'
        '    "carousel_slides": ["Slide 1 text...", "Slide 2 text...", ...all 8 slides],\n'
        '    "image_prompt": "detailed image generation prompt"\n'
        '}\n\n'
        "RULES:\n"
        "- Exactly 8 slides, each with a bold heading and 20-40 words of body text\n"
        "- image_prompt must describe a specific technical diagram, NOT abstract AI art\n"
        "- Return ONLY the JSON object, no markdown fences"
    )

    slides_response = await llm.ainvoke([
        SystemMessage(content=prompt_module.INSTAGRAM_PROMPT),
        HumanMessage(content=slides_msg),
    ])

    slides_data = _parse_json_response(_extract_text(slides_response.content), {
        "carousel_slides": [],
        "image_prompt": "A modern, clean technical diagram illustrating an AI concept, dark background, vector style",
    })

    log.info("instagram_content_generated",
             caption_length=len(caption_text),
             slide_count=len(slides_data.get("carousel_slides", [])))

    return {
        "caption": caption_text,
        "carousel_slides": slides_data.get("carousel_slides", []),
        "image_prompt": slides_data.get("image_prompt", ""),
    }


async def _generate_devto(category: ContentCategory, brief: dict, feedback: str = "") -> dict:
    """Generate Dev.to article in two steps: metadata first, then full body."""
    llm = _get_llm(max_output_tokens=32768)
    prompt_module = PROMPT_MAP[category]
    brief_text = _format_brief_for_llm(brief)

    feedback_block = f"\n\n--- VERIFICATION FEEDBACK (fix these issues) ---\n{feedback}\n--- END FEEDBACK ---\n" if feedback else ""

    meta_msg = (
        f"--- RESEARCH BRIEF ---\n{brief_text}\n--- END BRIEF ---\n\n"
        "Based on this brief and the article structure from your system prompt, provide ONLY:\n"
        '1. A compelling article title (max 100 chars)\n'
        '2. Exactly 4 tags (single lowercase words, no spaces)\n\n'
        'Return a JSON object with ONLY "title" and "tags" fields. No markdown fences.\n'
        'Example: {"title": "My Article Title", "tags": ["ai", "deeplearning", "nlp", "transformers"]}'
    )

    meta_response = await llm.ainvoke([
        SystemMessage(content="You are a technical writer. Generate a title and tags for a Dev.to article."),
        HumanMessage(content=meta_msg),
    ])

    meta = _parse_json_response(_extract_text(meta_response.content), {
        "title": brief.get("topic", "AI Update"),
        "tags": ["ai", "machinelearning", "deeplearning", "programming"],
    })

    body_msg = (
        f"--- RESEARCH BRIEF ---\n{brief_text}\n--- END BRIEF ---\n\n"
        f"{feedback_block}"
        f'Article title: {meta.get("title", "")}\n\n'
        "Now write the COMPLETE Dev.to article body in Markdown, following every structural "
        "requirement from your system prompt.\n\n"
        "CRITICAL RULES:\n"
        "- Write the FULL article, 1500-2500 words.\n"
        "- Start with a compelling Introduction paragraph. Hook the reader with a narrative paragraph.\n"
        "- ABSOLUTELY DO NOT start with 'TL;DR', bullet-point summaries, or summary boxes. Start with a flowing paragraph.\n"
        "- Include ALL sections from the template — Introduction through the final section.\n"
        "- Use proper Markdown: headers, bullet points, code blocks, tables.\n"
        "- If the brief has SOURCE URLs, include the primary link in the article (for papers, repos, tools). Link to the paper/source naturally in the text.\n"
        "- Do NOT wrap the output in JSON. Just write the raw Markdown article directly.\n"
        "- Do NOT add ```markdown fences around it. Start with the first heading.\n"
        "- Do NOT stop early. The article must cover every section to be complete.\n"
        "- End the article with the final section from the template.\n"
        "- ONLY use facts, numbers, and claims that appear in the RESEARCH BRIEF. Do NOT fabricate information."
    )

    body_response = await llm.ainvoke([
        SystemMessage(content=prompt_module.DEVTO_PROMPT),
        HumanMessage(content=body_msg),
    ])

    body_text = _extract_text(body_response.content).strip()
    if body_text.startswith("```"):
        body_text = re.sub(r"^```(?:markdown)?\s*\n?", "", body_text)
        body_text = re.sub(r"\n?```\s*$", "", body_text)
    body_text = _clean_latex(body_text.strip())
    body_text = _strip_tldr(body_text)

    log.info("devto_article_generated",
             title=meta.get("title", "")[:60],
             body_length=len(body_text),
             word_count=len(body_text.split()))

    return {
        "title": meta.get("title", brief.get("topic", "AI Update")),
        "body": body_text,
        "tags": meta.get("tags", ["ai", "machinelearning"]),
    }


def _strip_tldr(text: str) -> str:
    """Remove any TL;DR / TLDR section the LLM generates despite instructions not to."""
    cleaned = re.sub(
        r"^(?:#{1,3}\s*)?(?:\*{1,2})?TL;?DR(?::?\*{0,2})\s*\n.*?\n(?=\n*#\s)",
        "",
        text,
        count=1,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if cleaned != text:
        return cleaned.strip()

    cleaned = re.sub(
        r"^(?:\*{1,2})?TL;?DR(?::?\*{0,2})\s*.*?\n\n",
        "",
        text,
        count=1,
        flags=re.DOTALL | re.IGNORECASE,
    )
    return cleaned.strip()


def _clean_latex(text: str) -> str:
    """Remove LaTeX notation that Dev.to can't render, converting to readable alternatives."""
    text = re.sub(r"\$\$\s*(.*?)\s*\$\$", r"`\1`", text, flags=re.DOTALL)
    text = re.sub(r"\$([^$]+?)\$", r"`\1`", text)
    text = text.replace("\\mathcal{", "").replace("\\mathbb{", "")
    text = text.replace("\\text{", "").replace("\\mathrm{", "")
    for cmd in ["\\sum", "\\prod", "\\int", "\\frac", "\\sqrt", "\\log",
                "\\nabla", "\\partial", "\\infty", "\\approx", "\\leq", "\\geq"]:
        plain = cmd.replace("\\", "")
        text = text.replace(cmd, plain)
    text = re.sub(r"\\[a-zA-Z]+\{([^}]*)\}", r"\1", text)
    return text


def _format_brief_for_llm(brief: dict) -> str:
    """Format research brief into a comprehensive string for the LLM."""
    parts = []

    parts.append(f"TOPIC: {brief.get('topic', 'Unknown')}")
    parts.append("")

    summary = brief.get("summary", "")
    if summary:
        parts.append(f"SUMMARY:\n{summary}")
        parts.append("")

    key_points = brief.get("key_points", [])
    if key_points:
        parts.append("KEY FINDINGS & DETAILS:")
        for i, point in enumerate(key_points, 1):
            parts.append(f"  {i}. {point}")
        parts.append("")

    technical_details = brief.get("technical_details", "")
    if technical_details:
        parts.append(f"TECHNICAL DETAILS:\n{technical_details}")
        parts.append("")

    metrics = brief.get("metrics", {})
    if metrics:
        parts.append("QUANTITATIVE DATA:")
        for k, v in metrics.items():
            parts.append(f"  - {k}: {v}")
        parts.append("")

    source_urls = brief.get("source_urls", [])
    if source_urls:
        parts.append("SOURCE URLs:")
        for url in source_urls:
            parts.append(f"  - {url}")
        parts.append("")

    raw_sources = brief.get("raw_data", {})
    if raw_sources:
        parts.append("ADDITIONAL SOURCE CONTEXT:")
        for source_name, data in raw_sources.items():
            if not data:
                continue
            if isinstance(data, list):
                for item in data[:3]:
                    if isinstance(item, dict):
                        title = item.get("title") or item.get("name", "")
                        abstract = item.get("summary") or item.get("abstract") or item.get("tagline", "")
                        url = item.get("url", "")
                        if title:
                            parts.append(f"  - [{source_name}] {title}")
                        if abstract:
                            parts.append(f"    {abstract[:300]}")
                        if url:
                            parts.append(f"    URL: {url}")
        parts.append("")

    significance = brief.get("significance", "")
    if significance:
        parts.append(f"SIGNIFICANCE & IMPACT:\n{significance}")

    return "\n".join(parts)


def _parse_json_response(text: str, fallback: dict) -> dict:
    """Parse JSON from LLM response, handling markdown fences and edge cases."""
    cleaned = text.strip()

    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```\s*$", "", cleaned)
    cleaned = cleaned.strip()

    for attempt_text in [cleaned, text.strip()]:
        try:
            return json.loads(attempt_text)
        except (json.JSONDecodeError, ValueError):
            pass

        json_match = re.search(r"\{[\s\S]*\}", attempt_text)
        if json_match:
            try:
                return json.loads(json_match.group())
            except (json.JSONDecodeError, ValueError):
                pass

    # Last resort: try to fix common LLM JSON issues
    try:
        fixed = cleaned
        fixed = re.sub(r",\s*}", "}", fixed)
        fixed = re.sub(r",\s*]", "]", fixed)
        return json.loads(fixed)
    except (json.JSONDecodeError, ValueError):
        pass

    log.error(
        "failed_to_parse_content_json",
        text_start=text[:200],
        text_end=text[-200:] if len(text) > 200 else "",
        text_length=len(text),
    )
    return fallback
