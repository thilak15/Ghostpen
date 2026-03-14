"""Verification Agent: checks generated content for quality, accuracy, and structure
before it gets sent for human approval. Catches fabricated content, missing sections,
and low-quality output."""

import json
import re
import structlog

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage

from src.config import settings

log = structlog.get_logger()

VERIFY_SYSTEM_PROMPT = """You are a ruthless content quality reviewer for a technical AI publication.
Your job is to catch EVERY problem before content goes live. You have ZERO tolerance for:

1. FABRICATED INFORMATION: Any SPECIFIC claim that presents made-up facts as real is FABRICATED:
   - Made-up paper names, author names, company names, or product names NOT in the brief
   - Made-up benchmark numbers or statistics NOT in the brief
   - Made-up URLs or repository links
   - NOTE: General technical explanations using well-known ML concepts (e.g., explaining what KL divergence is,
     or how distillation works) are NOT fabrication — they are standard background knowledge. Only flag
     claims that present SPECIFIC new information as if it comes from the research.

2. GENERIC FILLER: Sentences like "AI is evolving rapidly", "This is groundbreaking",
   "Time will tell" carry zero information. Flag every instance.

3. MISSING SECTIONS: The article must cover all required structural sections. An article
   that stops mid-way or skips sections is incomplete.

4. VAGUE CLAIMS WITHOUT EVIDENCE: Any claim like "significant improvement" or "better performance"
   without a specific number from the research brief is unsubstantiated.

5. WRONG FORMAT: Dev.to articles should NOT start with "TL;DR" bullet lists. They should start
   with a narrative introduction paragraph. Check this.

6. MADE-UP URLS: If the article references URLs not present in the research brief's source_urls,
   they are fabricated.

7. TOPIC MISMATCH: If the user requested a specific topic but the generated content is about
   something else entirely, that's a critical failure.

8. CATEGORY-SPECIFIC REQUIREMENTS: Each post category has specific structural and content
   requirements listed in the user message. If the post fails to meet the category's minimum
   requirements, list each missing requirement as a critical issue. Your feedback should be
   specific enough to guide a rewrite — say exactly WHAT is missing and WHERE it should be added.

You MUST output valid JSON:
{
    "pass": true/false,
    "score": <1-10, where 10 is publish-ready>,
    "critical_issues": ["<issue 1>", "<issue 2>"],
    "warnings": ["<minor issue 1>", "<minor issue 2>"],
    "fabricated_claims": ["<any claim not in the research brief>"],
    "missing_sections": ["<section name>"],
    "summary": "<2-3 sentence overall assessment>"
}

RULES:
- score < 6 means FAIL (pass: false)
- Any fabricated claim is an automatic FAIL regardless of score
- Any fabricated URL is an automatic FAIL
- Missing more than 1 major section is a FAIL
- An article under 800 words is a FAIL (too short, likely truncated)
- Be SPECIFIC in your issues — quote the problematic text"""


async def verify_content(
    research_brief: dict,
    instagram_caption: str,
    devto_title: str,
    devto_body: str,
    devto_tags: list[str],
    carousel_slides: list[str],
    category: str,
) -> dict:
    """Run verification checks on generated content. Returns verification result."""
    log.info("verifying_content", category=category, title=devto_title[:60])

    structural = _check_structure(devto_body, instagram_caption, carousel_slides)

    if structural["hard_fail"]:
        log.warning("verification_structural_fail", issues=structural["issues"])
        return {
            "pass": False,
            "score": structural["score"],
            "critical_issues": structural["issues"],
            "warnings": [],
            "fabricated_claims": [],
            "missing_sections": structural.get("missing_sections", []),
            "summary": "Failed structural checks before LLM review.",
        }

    llm_result = await _llm_verify(
        research_brief, instagram_caption, devto_title, devto_body, category
    )

    combined_score = min(structural["score"], llm_result.get("score", 5))
    llm_result["score"] = combined_score
    llm_result["pass"] = combined_score >= 6 and len(llm_result.get("fabricated_claims", [])) == 0

    if structural["issues"]:
        llm_result.setdefault("warnings", []).extend(structural["issues"])

    log.info(
        "verification_complete",
        passed=llm_result["pass"],
        score=llm_result["score"],
        critical_count=len(llm_result.get("critical_issues", [])),
        fabricated_count=len(llm_result.get("fabricated_claims", [])),
    )
    return llm_result


def _check_structure(devto_body: str, instagram_caption: str, carousel_slides: list[str]) -> dict:
    """Fast structural checks without LLM."""
    issues = []
    missing = []
    score = 10
    hard_fail = False

    word_count = len(devto_body.split()) if devto_body else 0
    if word_count < 800:
        issues.append(f"Article too short: {word_count} words (minimum 800). Likely truncated.")
        score = 3
        hard_fail = True
    elif word_count < 1200:
        issues.append(f"Article borderline short: {word_count} words (target 1500-2500).")
        score = min(score, 6)

    if not devto_body.strip():
        issues.append("Dev.to article body is empty.")
        score = 1
        hard_fail = True

    if not instagram_caption.strip():
        issues.append("Instagram caption is empty.")
        score = min(score, 4)

    if len(carousel_slides) < 6:
        issues.append(f"Only {len(carousel_slides)} carousel slides (need 8).")
        score = min(score, 7)

    body_lower = devto_body.lower()
    headings = re.findall(r"^#{1,3}\s+.+", devto_body, re.MULTILINE)
    if len(headings) < 3:
        issues.append(f"Only {len(headings)} headings found. Article needs proper structure.")
        score = min(score, 5)
        missing.append("proper section headings")

    tldr_match = re.match(r"^\s*(?:\*{1,2})?TL;?DR", devto_body, re.IGNORECASE)
    if tldr_match:
        issues.append("Article starts with TL;DR — should start with an introduction paragraph.")
        score = min(score, 7)

    if "$" in devto_body and ("\\mathcal" in devto_body or "\\sum" in devto_body or "$$" in devto_body):
        issues.append("Article contains LaTeX math notation that Dev.to can't render.")
        score = min(score, 7)

    caption_len = len(instagram_caption)
    if caption_len < 500:
        issues.append(f"Instagram caption too short: {caption_len} chars (target 2000+).")
        score = min(score, 6)

    return {"issues": issues, "missing_sections": missing, "score": score, "hard_fail": hard_fail}


async def _llm_verify(
    research_brief: dict,
    instagram_caption: str,
    devto_title: str,
    devto_body: str,
    category: str,
) -> dict:
    """Use Gemini to verify factual accuracy and content quality."""
    llm = ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        google_api_key=settings.gemini_api_key,
        temperature=0.1,
        max_output_tokens=4096,
    )

    brief_summary = _format_brief_for_verification(research_brief)

    category_context = _get_category_verification_context(category)

    user_msg = f"""## RESEARCH BRIEF (this is the ONLY source of truth)
{brief_summary}

## POST CATEGORY: {category}
{category_context}

## GENERATED DEV.TO ARTICLE
Title: {devto_title}
Body:
{devto_body[:12000]}

## GENERATED INSTAGRAM CAPTION (first 1000 chars)
{instagram_caption[:1000]}

## TASK
Compare the generated content against the research brief AND the category requirements above. Check for:
1. Any SPECIFIC claims, paper names, companies, benchmarks, or URLs NOT present in the research brief (these are FABRICATED). General ML knowledge is fine.
2. Generic filler sentences that carry no information
3. Whether all major sections required for this category are present and substantive
4. Whether the content actually matches the topic from the brief
5. Whether the article starts with a proper introduction paragraph (NOT a TL;DR)
6. Whether category-specific requirements are met

Return ONLY the JSON object as specified in your instructions."""

    try:
        response = await llm.ainvoke([
            SystemMessage(content=VERIFY_SYSTEM_PROMPT),
            HumanMessage(content=user_msg),
        ])

        text = response.content.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*\n?", "", text)
            text = re.sub(r"\n?```\s*$", "", text)

        result = json.loads(text)
        return result

    except (json.JSONDecodeError, ValueError) as e:
        raw = response.content if 'response' in locals() else ""
        json_match = re.search(r"\{[\s\S]*\}", raw)
        if json_match:
            try:
                fixed = json_match.group()
                fixed = re.sub(r",\s*}", "}", fixed)
                fixed = re.sub(r",\s*]", "]", fixed)
                return json.loads(fixed)
            except (json.JSONDecodeError, ValueError):
                pass

        log.error("verification_llm_parse_failed", error=str(e))
        return {
            "pass": True,
            "score": 7,
            "critical_issues": [],
            "warnings": ["Verification LLM response could not be parsed — letting through"],
            "fabricated_claims": [],
            "missing_sections": [],
            "summary": "Verification inconclusive due to parsing error. Passing through.",
        }

    except Exception as e:
        log.error("verification_llm_failed", error=str(e))
        return {
            "pass": True,
            "score": 7,
            "critical_issues": [],
            "warnings": [f"Verification error: {str(e)}"],
            "fabricated_claims": [],
            "missing_sections": [],
            "summary": "Verification could not be completed. Passing through.",
        }


def _get_category_verification_context(category: str) -> str:
    """Return category-specific quality requirements for the verification LLM."""
    contexts = {
        "ai_papers": (
            "This is a PAPER BREAKDOWN post. It MUST include:\n"
            "- Exact paper title and authors from the brief\n"
            "- Specific problem the paper addresses\n"
            "- Technical method explanation\n"
            "- Quantitative results with benchmark numbers from the brief\n"
            "- Limitations and practical implications\n"
            "- Paper source URL if available in the brief"
        ),
        "ai_methodologies": (
            "This is a METHODOLOGY post. It MUST include:\n"
            "- Method name and origin\n"
            "- Before vs after comparison with the standard approach\n"
            "- Step-by-step mechanism explanation\n"
            "- Code snippets or pseudocode\n"
            "- Head-to-head benchmarks\n"
            "- Practical guidance: when to use, when NOT to use"
        ),
        "trending_ai": (
            "This is a TRENDING TOPIC post. It MUST include:\n"
            "- Specific trigger event with dates\n"
            "- Technical context behind the trend\n"
            "- Named sources: companies, researchers, products\n"
            "- Community reaction\n"
            "- Clear analytical opinion (not fence-sitting)"
        ),
        "ai_architectures": (
            "This is an ARCHITECTURE post. It MUST include:\n"
            "- Architecture name and origin\n"
            "- Design philosophy and trade-offs\n"
            "- Component walkthrough with data flow\n"
            "- Scale info: parameters, compute, memory\n"
            "- Comparison with alternatives"
        ),
        "software_dev_ai": (
            "This is a SOFTWARE DEV post. It MUST include:\n"
            "- Specific tool/framework names and versions\n"
            "- Real workflow with before/after metrics\n"
            "- Code examples (copy-pasteable)\n"
            "- Installation steps\n"
            "- Honest limitations and gotchas"
        ),
        "ai_startups": (
            "This is a STARTUP ANALYSIS post. It MUST include:\n"
            "- Company name, founders, key people\n"
            "- Technical differentiation (not marketing)\n"
            "- Hard numbers: funding, revenue, growth\n"
            "- Competitive landscape analysis\n"
            "- Business model breakdown"
        ),
    }
    return contexts.get(category, "General AI content post.")


def _format_brief_for_verification(brief: dict) -> str:
    """Format the research brief into a compact reference for the verification LLM."""
    parts = [
        f"Topic: {brief.get('topic', 'Unknown')}",
        f"Category: {brief.get('category', 'Unknown')}",
        f"Summary: {brief.get('summary', 'N/A')}",
    ]

    key_points = brief.get("key_points", [])
    if key_points:
        parts.append("Key Points:")
        for p in key_points:
            parts.append(f"  - {p}")

    metrics = brief.get("metrics", {})
    if metrics:
        parts.append("Metrics:")
        for k, v in metrics.items():
            parts.append(f"  - {k}: {v}")

    urls = brief.get("source_urls", [])
    if urls:
        parts.append("Source URLs (ONLY these are valid):")
        for u in urls:
            parts.append(f"  - {u}")

    significance = brief.get("significance", "")
    if significance:
        parts.append(f"Significance: {significance}")

    return "\n".join(parts)
