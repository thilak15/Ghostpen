"""Shared state definitions for the LangGraph pipeline."""

from typing import TypedDict, Literal
from pydantic import BaseModel


class ResearchBrief(BaseModel):
    """Output of the Research Agent for a single category."""
    category: str
    topic: str
    summary: str
    key_points: list[str]
    source_urls: list[str]
    raw_data: dict = {}


class GeneratedContent(BaseModel):
    """Output of the Content Generator Agent."""
    instagram_caption: str
    instagram_carousel_slides: list[str] = []
    devto_title: str
    devto_body: str
    devto_tags: list[str]
    image_prompt: str


class SEOOptimized(BaseModel):
    """Output of the SEO/Viral Optimizer Agent."""
    hashtags: list[str]
    optimized_instagram_caption: str
    optimized_devto_title: str
    optimized_devto_body: str
    suggested_posting_time: str = ""


class ApprovalResult(BaseModel):
    """Result of the human approval step."""
    approved: bool
    edit_instructions: str = ""
    approved_by: str = ""


class PipelineState(TypedDict, total=False):
    """Full state flowing through the LangGraph pipeline."""
    category: str
    post_id: int

    # Research phase
    research_brief: dict

    # Content generation phase
    generated_content: dict

    # SEO phase
    seo_optimized: dict

    # Image generation phase
    image_url: str
    image_public_url: str

    # Approval phase
    approval_result: dict

    # Publishing phase
    instagram_post_url: str
    devto_article_url: str

    # Verification
    verification_result: dict
    verification_attempts: int

    # Rejection regeneration
    rejection_feedback: str

    # Control flow
    status: str
    error: str
