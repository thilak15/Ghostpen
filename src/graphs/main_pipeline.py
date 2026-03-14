"""Main LangGraph pipeline connecting all agents.

Pipeline flow:
  research -> generate_content -> optimize_seo -> generate_image -> 
  request_approval -> [INTERRUPT: wait for human] -> publish
"""

import structlog
from datetime import datetime
from langgraph.graph import StateGraph, END

from src.db.models import ContentCategory, Post, PostStatus
from src.db.database import create_post, update_post_status, get_post
from src.graphs.state import PipelineState
from src.agents.research.agent import (
    research_category, research_topic_candidates,
    synthesize_brief_for_topic, research_custom_topic,
)
from src.db.models import TopicSelection
from src.db.database import create_topic_selection, update_topic_selection
from src.agents.approval.telegram import send_topic_selection, send_status_message
from src.agents.content.agent import generate_content
from src.agents.verification.agent import verify_content
from src.agents.seo.agent import optimize_content
from src.utils.image_gen import generate_image
from src.utils.image_upload import upload_image
from src.agents.approval.agent import request_approval
from src.agents.publisher.agent import publish_post

log = structlog.get_logger()


# ─── Node Functions ───────────────────────────────────────────────


async def research_node(state: PipelineState) -> PipelineState:
    """Run research for the given category."""
    category = ContentCategory(state["category"])
    log.info("pipeline_research", category=category.value)

    try:
        brief = await research_category(category)

        post = Post(
            category=category,
            status=PostStatus.PENDING_APPROVAL,
            topic=brief.get("topic", "Unknown Topic"),
            source_urls=brief.get("source_urls", []),
            research_brief=brief.get("summary", ""),
            research_data=brief,
        )
        post = await create_post(post)

        return {
            **state,
            "research_brief": brief,
            "post_id": post.id,
            "status": "researched",
        }
    except Exception as e:
        log.error("research_failed", error=str(e), category=state["category"])
        return {**state, "status": "failed", "error": str(e)}


async def generate_content_node(state: PipelineState) -> PipelineState:
    """Generate Instagram and Dev.to content from research brief."""
    if state.get("status") == "failed":
        return state

    category = ContentCategory(state["category"])
    brief = state["research_brief"]
    feedback = state.get("rejection_feedback", "")
    log.info("pipeline_generate_content", post_id=state.get("post_id"), has_rejection_feedback=bool(feedback))

    try:
        content = await generate_content(category, brief, feedback=feedback)

        await update_post_status(
            state["post_id"],
            PostStatus.PENDING_APPROVAL,
            instagram_caption=content["instagram_caption"],
            instagram_carousel_slides=content["instagram_carousel_slides"],
            devto_title=content["devto_title"],
            devto_body=content["devto_body"],
            devto_tags=content["devto_tags"],
            image_prompt=content["image_prompt"],
        )

        return {
            **state,
            "generated_content": content,
            "status": "content_generated",
        }
    except Exception as e:
        log.error("content_generation_failed", error=str(e))
        return {**state, "status": "failed", "error": str(e)}


async def verify_content_node(state: PipelineState) -> PipelineState:
    """Verify generated content for quality, accuracy, and structure."""
    if state.get("status") == "failed":
        return state

    content = state["generated_content"]
    brief = state["research_brief"]
    post_id = state.get("post_id")
    attempts = state.get("verification_attempts", 0)
    log.info("pipeline_verify_content", post_id=post_id, attempt=attempts + 1)

    try:
        result = await verify_content(
            research_brief=brief,
            instagram_caption=content.get("instagram_caption", ""),
            devto_title=content.get("devto_title", ""),
            devto_body=content.get("devto_body", ""),
            devto_tags=content.get("devto_tags", []),
            carousel_slides=content.get("instagram_carousel_slides", []),
            category=state["category"],
        )

        passed = result.get("pass", False)
        score = result.get("score", 0)

        await update_post_status(post_id, PostStatus.PENDING_APPROVAL, verification_score=score)

        if not passed and attempts < 1:
            issues_preview = result.get("critical_issues", [])[:3]
            log.warning(
                "verification_failed_regenerating",
                post_id=post_id,
                score=score,
                issues=issues_preview,
            )

            await send_status_message(
                f"🔄 Post #{post_id} failed quality check (score: {score}/10).\n"
                f"Regenerating with fixes...\n"
                f"Issues: {'; '.join(issues_preview[:2])}"
            )

            feedback = _build_regeneration_feedback(result, category=state["category"])
            category = ContentCategory(state["category"])
            new_content = await generate_content(category, brief, feedback=feedback)

            await update_post_status(
                post_id,
                PostStatus.PENDING_APPROVAL,
                instagram_caption=new_content["instagram_caption"],
                instagram_carousel_slides=new_content["instagram_carousel_slides"],
                devto_title=new_content["devto_title"],
                devto_body=new_content["devto_body"],
                devto_tags=new_content["devto_tags"],
                image_prompt=new_content["image_prompt"],
            )

            return {
                **state,
                "generated_content": new_content,
                "verification_attempts": attempts + 1,
                "status": "content_generated",
            }

        if not passed:
            log.error(
                "verification_failed_final",
                post_id=post_id,
                score=score,
                issues=result.get("critical_issues", []),
            )
            issues_text = "\n".join(f"- {i}" for i in result.get("critical_issues", [])[:5])
            await send_status_message(
                f"⚠️ Post #{post_id} failed quality check (score: {score}/10)\n\n"
                f"Issues:\n{issues_text}\n\n"
                f"The post will still be sent for your review, but please check carefully."
            )

        return {
            **state,
            "verification_result": result,
            "verification_attempts": attempts + 1,
            "status": "verified",
        }

    except Exception as e:
        log.error("verification_node_failed", error=str(e), post_id=post_id)
        return {**state, "status": "verified"}


CATEGORY_QUALITY_GUIDE = {
    "ai_papers": (
        "This is an AI PAPERS post. A good papers post MUST:\n"
        "- Name the exact paper title, authors (first author + et al.), and publication venue/date\n"
        "- Explain the specific PROBLEM the paper addresses with prior SOTA numbers\n"
        "- Describe the METHOD in technical detail — architecture, loss function, training procedure\n"
        "- Include at least 2 quantitative results with benchmark names and numbers\n"
        "- Discuss limitations the authors acknowledge\n"
        "- Include the paper's source URL\n"
        "- ALL claims must come from the research brief — do NOT invent paper details"
    ),
    "ai_methodologies": (
        "This is an AI METHODOLOGIES post. A good methodology post MUST:\n"
        "- Name the method, who proposed it, and where it was published\n"
        "- Show 'before vs after' — what was the standard approach vs this new method\n"
        "- Explain the mechanism step by step — what it actually does differently\n"
        "- Include implementation details: framework, compute requirements, code availability\n"
        "- Cite head-to-head benchmarks with numbers\n"
        "- Provide a practical guide: when to use it and when NOT to\n"
        "- Include code snippets or pseudocode"
    ),
    "trending_ai": (
        "This is a TRENDING AI post. A good trending post MUST:\n"
        "- State exactly WHAT is trending and WHY now — the specific trigger event\n"
        "- Provide technical context, not just hype\n"
        "- Cite specific sources: company names, version numbers, release dates\n"
        "- Include community reaction from researchers/developers\n"
        "- Give an informed opinion — take a clear stance\n"
        "- Separate hype from substance with evidence"
    ),
    "ai_architectures": (
        "This is an AI ARCHITECTURES post. A good architecture post MUST:\n"
        "- Name the architecture, who built it, and what system/paper it comes from\n"
        "- Explain the design philosophy and trade-offs\n"
        "- Walk through components with data flow: what goes in, what happens, what comes out\n"
        "- Include scale info: parameter counts, FLOPs, memory footprint\n"
        "- Compare with alternative architectures\n"
        "- Include code or ASCII diagrams"
    ),
    "software_dev_ai": (
        "This is a SOFTWARE DEV AI post. A good software dev post MUST:\n"
        "- Name specific tools and versions — not generic 'AI coding tools'\n"
        "- Show real workflows with before/after metrics\n"
        "- Include actual code patterns — prompts, APIs, configuration\n"
        "- Measure impact: dev speed, bug rates, review time with numbers\n"
        "- Be honest about limitations and failure modes\n"
        "- Provide installation steps and minimal working example"
    ),
    "ai_startups": (
        "This is an AI STARTUPS post. A good startup post MUST:\n"
        "- Name the company, founders, founding year, HQ location\n"
        "- Explain the technical differentiation — what specific approach they use\n"
        "- Include hard numbers: funding, round, revenue, user count, growth\n"
        "- Map the competitive landscape — who are the competitors\n"
        "- Analyze the business model — how they make money\n"
        "- Give an investment/adoption take with reasoning"
    ),
}


def _build_regeneration_feedback(verification_result: dict, category: str = "") -> str:
    """Build category-aware feedback from verification issues for content regeneration."""
    parts = ["The previous version of this content FAILED quality review. You MUST fix ALL issues below:\n"]

    category_guide = CATEGORY_QUALITY_GUIDE.get(category, "")
    if category_guide:
        parts.append(f"=== QUALITY REQUIREMENTS FOR THIS CATEGORY ===\n{category_guide}\n")

    parts.append("=== SPECIFIC ISSUES TO FIX ===")

    for issue in verification_result.get("critical_issues", []):
        parts.append(f"CRITICAL: {issue}")

    for claim in verification_result.get("fabricated_claims", []):
        parts.append(f"FABRICATED — REMOVE THIS: {claim}")

    for section in verification_result.get("missing_sections", []):
        parts.append(f"MISSING SECTION — ADD THIS: {section}")

    for warning in verification_result.get("warnings", [])[:5]:
        parts.append(f"FIX: {warning}")

    parts.append(
        "\n=== MANDATORY RULES ===\n"
        "- ONLY use facts, numbers, and claims from the RESEARCH BRIEF\n"
        "- Do NOT invent paper names, author names, benchmark numbers, or URLs\n"
        "- Write the COMPLETE article — all sections, 1500-2500 words\n"
        "- Start with a narrative introduction, NOT a TL;DR\n"
        "- Every quantitative claim needs a source from the brief"
    )
    return "\n".join(parts)


async def optimize_seo_node(state: PipelineState) -> PipelineState:
    """Optimize content for SEO and virality."""
    if state.get("status") == "failed":
        return state

    content = state["generated_content"]
    brief = state["research_brief"]
    log.info("pipeline_optimize_seo", post_id=state.get("post_id"))

    try:
        optimized = await optimize_content(
            category=state["category"],
            instagram_caption=content["instagram_caption"],
            devto_title=content["devto_title"],
            devto_body=content["devto_body"],
            topic=brief.get("topic", ""),
        )

        await update_post_status(
            state["post_id"],
            PostStatus.PENDING_APPROVAL,
            hashtags=optimized.get("hashtags", []),
            instagram_caption=optimized.get("optimized_instagram_caption", content["instagram_caption"]),
            optimized_title=optimized.get("optimized_devto_title", content["devto_title"]),
            devto_body=optimized.get("optimized_devto_body", content["devto_body"]),
        )

        return {
            **state,
            "seo_optimized": optimized,
            "status": "seo_optimized",
        }
    except Exception as e:
        log.error("seo_optimization_failed", error=str(e))
        return {**state, "status": "seo_optimized"}  # non-fatal, continue


async def generate_image_node(state: PipelineState) -> PipelineState:
    """Generate image with Imagen 3 and upload to Cloudinary."""
    if state.get("status") == "failed":
        return state

    content = state["generated_content"]
    image_prompt = content.get("image_prompt", "")
    post_id = state["post_id"]
    log.info("pipeline_generate_image", post_id=post_id)

    try:
        image_bytes = await generate_image(image_prompt)
        if not image_bytes:
            log.warning("image_generation_returned_none", post_id=post_id)
            return {**state, "status": "image_skipped"}

        public_url = await upload_image(image_bytes, filename=f"post_{post_id}")
        await update_post_status(post_id, PostStatus.PENDING_APPROVAL, image_public_url=public_url)

        return {
            **state,
            "image_url": public_url,
            "image_public_url": public_url,
            "status": "image_generated",
        }
    except Exception as e:
        log.error("image_pipeline_failed", error=str(e))
        return {**state, "status": "image_skipped"}  # non-fatal


async def request_approval_node(state: PipelineState) -> PipelineState:
    """Send post for human approval via Telegram and email."""
    if state.get("status") == "failed":
        return state

    post_id = state["post_id"]
    brief = state["research_brief"]
    content = state["generated_content"]
    log.info("pipeline_request_approval", post_id=post_id)

    # Try to read image bytes for Telegram preview
    image_bytes = None
    if state.get("image_public_url"):
        import httpx
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(state["image_public_url"])
                if resp.status_code == 200:
                    image_bytes = resp.content
        except Exception:
            pass

    optimized = state.get("seo_optimized", {})
    ig_caption = optimized.get("optimized_instagram_caption", content.get("instagram_caption", ""))
    devto_title = optimized.get("optimized_devto_title", content.get("devto_title", ""))

    await request_approval(
        post_id=post_id,
        category=state["category"],
        topic=brief.get("topic", ""),
        instagram_caption=ig_caption,
        devto_title=devto_title,
        devto_body=content.get("devto_body", ""),
        image_bytes=image_bytes,
        image_url=state.get("image_public_url", ""),
    )

    return {**state, "status": "awaiting_approval"}


async def publish_node(state: PipelineState) -> PipelineState:
    """Publish approved post to all platforms."""
    post_id = state["post_id"]

    post = await get_post(post_id)
    if not post or post.status != PostStatus.APPROVED:
        log.info("post_not_approved_skipping", post_id=post_id, status=post.status.value if post else "not_found")
        return {**state, "status": "skipped_not_approved"}

    log.info("pipeline_publish", post_id=post_id)
    results = await publish_post(post_id)

    ig_url = results.get("instagram", {}).get("permalink", "")
    devto_url = results.get("devto", {}).get("url", "")

    return {
        **state,
        "instagram_post_url": ig_url,
        "devto_article_url": devto_url,
        "status": "published" if (ig_url or devto_url) else "publish_failed",
    }


# ─── Routing Functions ────────────────────────────────────────────


def should_continue_after_research(state: PipelineState) -> str:
    if state.get("status") == "failed":
        return END
    return "generate_content"


def _route_after_verification(state: PipelineState) -> str:
    """After verification: if regenerated (status=content_generated), re-verify. Otherwise continue."""
    if state.get("status") == "content_generated":
        return "verify_content"
    return "optimize_seo"


def should_continue_after_approval(state: PipelineState) -> str:
    return END  # Pipeline pauses here; publish is triggered separately after human approval


# ─── Graph Construction ───────────────────────────────────────────


def build_content_pipeline() -> StateGraph:
    """Build the full content generation pipeline (up to approval request).
    
    Publishing is triggered separately after human approval.
    """
    graph = StateGraph(PipelineState)

    graph.add_node("research", research_node)
    graph.add_node("generate_content", generate_content_node)
    graph.add_node("verify_content", verify_content_node)
    graph.add_node("optimize_seo", optimize_seo_node)
    graph.add_node("generate_image", generate_image_node)
    graph.add_node("request_approval", request_approval_node)

    graph.set_entry_point("research")

    graph.add_conditional_edges("research", should_continue_after_research)
    graph.add_edge("generate_content", "verify_content")
    graph.add_conditional_edges("verify_content", _route_after_verification)
    graph.add_edge("optimize_seo", "generate_image")
    graph.add_edge("generate_image", "request_approval")
    graph.add_edge("request_approval", END)

    return graph.compile()


def build_publish_pipeline() -> StateGraph:
    """Build the publishing pipeline (runs after approval)."""
    graph = StateGraph(PipelineState)

    graph.add_node("publish", publish_node)
    graph.set_entry_point("publish")
    graph.add_edge("publish", END)

    return graph.compile()


# Compiled pipeline instances
content_pipeline = build_content_pipeline()
publish_pipeline = build_publish_pipeline()


async def run_content_pipeline(category: str) -> dict:
    """Run the full content pipeline for a given category."""
    initial_state: PipelineState = {
        "category": category,
        "status": "starting",
    }

    log.info("starting_content_pipeline", category=category)
    result = await content_pipeline.ainvoke(initial_state)
    log.info("content_pipeline_complete", category=category, status=result.get("status"), post_id=result.get("post_id"))
    return result


async def run_publish_pipeline(post_id: int) -> dict:
    """Run the publishing pipeline for an approved post."""
    initial_state: PipelineState = {
        "post_id": post_id,
        "category": "",
        "status": "approved",
    }

    log.info("starting_publish_pipeline", post_id=post_id)
    result = await publish_pipeline.ainvoke(initial_state)
    log.info("publish_pipeline_complete", post_id=post_id, status=result.get("status"))
    return result


# ─── Phase-based Pipelines ────────────────────────────────────


async def run_topic_selection(category: str) -> dict:
    """Phase 1: Research + send topic candidates to Telegram for user selection."""
    log.info("starting_topic_selection", category=category)
    cat = ContentCategory(category)

    try:
        candidates, raw_data = await research_topic_candidates(cat)

        ts = TopicSelection(
            category=cat,
            candidates=candidates,
            raw_data=raw_data,
        )
        ts = await create_topic_selection(ts)

        msg_id = await send_topic_selection(category, ts.id, candidates)
        if msg_id:
            await update_topic_selection(ts.id, telegram_message_id=msg_id)

        log.info("topic_selection_sent", category=category, selection_id=ts.id, candidate_count=len(candidates))
        return {"status": "awaiting_topic_selection", "selection_id": ts.id}

    except Exception as e:
        log.error("topic_selection_failed", category=category, error=str(e))
        return {"status": "failed", "error": str(e)}


async def run_generation_from_selection(selection_id: int, selected_index: int) -> dict:
    """Phase 2: Generate content for the user-selected topic."""
    from src.db.database import get_topic_selection

    ts = await get_topic_selection(selection_id)
    if not ts:
        log.error("topic_selection_not_found", selection_id=selection_id)
        return {"status": "failed", "error": "Topic selection not found"}

    candidates = ts.candidates
    raw_data = ts.raw_data
    category = ContentCategory(ts.category)

    if selected_index >= len(candidates):
        selected_index = 0
    selected_topic = candidates[selected_index]

    await update_topic_selection(selection_id, selected_index=selected_index)
    log.info("topic_selected", selection_id=selection_id, topic=selected_topic.get("title", ""))

    brief = await synthesize_brief_for_topic(category, raw_data, selected_topic)

    post = Post(
        category=category,
        status=PostStatus.PENDING_APPROVAL,
        topic=brief.get("topic", selected_topic.get("title", "Unknown")),
        source_urls=brief.get("source_urls", []),
        research_brief=brief.get("summary", ""),
        research_data=brief,
    )
    post = await create_post(post)

    initial_state: PipelineState = {
        "category": category.value,
        "post_id": post.id,
        "research_brief": brief,
        "status": "researched",
    }

    log.info("starting_generation_pipeline", post_id=post.id, topic=brief.get("topic", ""))
    result = await generation_pipeline.ainvoke(initial_state)
    log.info("generation_pipeline_complete", post_id=post.id, status=result.get("status"))
    return result


async def run_custom_topic_pipeline(category: str, user_topic: str) -> dict:
    """Full pipeline for a user-specified custom topic."""
    log.info("starting_custom_topic_pipeline", category=category, topic=user_topic)
    cat = ContentCategory(category)

    try:
        brief = await research_custom_topic(cat, user_topic)

        post = Post(
            category=cat,
            status=PostStatus.PENDING_APPROVAL,
            topic=brief.get("topic", user_topic),
            source_urls=brief.get("source_urls", []),
            research_brief=brief.get("summary", ""),
            research_data=brief,
        )
        post = await create_post(post)

        initial_state: PipelineState = {
            "category": category,
            "post_id": post.id,
            "research_brief": brief,
            "status": "researched",
        }

        result = await generation_pipeline.ainvoke(initial_state)
        log.info("custom_topic_pipeline_complete", post_id=post.id, status=result.get("status"))
        return result

    except Exception as e:
        log.error("custom_topic_pipeline_failed", category=category, topic=user_topic, error=str(e))
        return {"status": "failed", "error": str(e)}


# Build the generation-only pipeline (skips research, starts at generate_content)
def build_generation_pipeline() -> StateGraph:
    """Build pipeline that starts from an existing brief (post-research)."""
    graph = StateGraph(PipelineState)

    graph.add_node("generate_content", generate_content_node)
    graph.add_node("verify_content", verify_content_node)
    graph.add_node("optimize_seo", optimize_seo_node)
    graph.add_node("generate_image", generate_image_node)
    graph.add_node("request_approval", request_approval_node)

    graph.set_entry_point("generate_content")
    graph.add_edge("generate_content", "verify_content")
    graph.add_conditional_edges("verify_content", _route_after_verification)
    graph.add_edge("optimize_seo", "generate_image")
    graph.add_edge("generate_image", "request_approval")
    graph.add_edge("request_approval", END)

    return graph.compile()


generation_pipeline = build_generation_pipeline()


async def run_rejection_regeneration(rejected_post_id: int) -> dict:
    """Regenerate content after user rejection, using the same research brief.

    Creates a new Post record and runs the full generation pipeline
    (generate → verify → SEO → image → approval).
    """
    log.info("starting_rejection_regeneration", rejected_post_id=rejected_post_id)

    original = await get_post(rejected_post_id)
    if not original:
        log.error("rejected_post_not_found", post_id=rejected_post_id)
        return {"status": "failed", "error": "Original post not found"}

    brief = original.research_data or {}
    if not brief:
        brief = {
            "topic": original.topic,
            "summary": original.research_brief or "",
            "source_urls": original.source_urls or [],
            "key_points": [],
        }

    category = original.category
    rejection_feedback = _build_rejection_feedback(original)

    new_post = Post(
        category=category,
        status=PostStatus.PENDING_APPROVAL,
        topic=original.topic,
        source_urls=original.source_urls or [],
        research_brief=original.research_brief or "",
        research_data=brief,
    )
    new_post = await create_post(new_post)

    await send_status_message(
        f"🔄 Regenerating post for: {original.topic}\n"
        f"(Rejected version was Post #{rejected_post_id})\n"
        f"New Post #{new_post.id} — this takes ~2 minutes."
    )

    initial_state: PipelineState = {
        "category": category.value,
        "post_id": new_post.id,
        "research_brief": brief,
        "status": "researched",
        "rejection_feedback": rejection_feedback,
    }

    result = await generation_pipeline.ainvoke(initial_state)
    log.info(
        "rejection_regeneration_complete",
        original_id=rejected_post_id,
        new_id=new_post.id,
        status=result.get("status"),
    )
    return result


def _build_rejection_feedback(post: Post) -> str:
    """Build feedback for regeneration based on the rejected post's content."""
    category = post.category.value
    guide = CATEGORY_QUALITY_GUIDE.get(category, "")

    parts = [
        "The PREVIOUS version of this post was REJECTED by the human reviewer. "
        "You MUST generate a substantially BETTER version. Do NOT repeat the same content.\n",
    ]

    if guide:
        parts.append(f"=== CATEGORY REQUIREMENTS ({category}) ===\n{guide}\n")

    parts.append(
        "=== WHAT TO IMPROVE ===\n"
        "- Write MORE in-depth technical content, not surface-level\n"
        "- Include ALL required sections for this category — leave nothing out\n"
        "- Use ONLY facts from the research brief — do not fabricate\n"
        "- Make the introduction compelling — hook the reader immediately\n"
        "- Include specific numbers, benchmarks, and examples\n"
        "- Complete the FULL article (1500-2500 words for Dev.to)\n"
        "- Do NOT start with TL;DR"
    )
    return "\n".join(parts)
