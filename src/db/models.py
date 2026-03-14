import enum
from datetime import datetime

from sqlalchemy import (
    Column, String, Text, Integer, DateTime, Enum, JSON, Boolean, func
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class PostStatus(str, enum.Enum):
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    PUBLISHED = "published"
    FAILED = "failed"


class ContentCategory(str, enum.Enum):
    AI_PAPERS = "ai_papers"
    AI_METHODOLOGIES = "ai_methodologies"
    TRENDING_AI = "trending_ai"
    AI_ARCHITECTURES = "ai_architectures"
    SOFTWARE_DEV_AI = "software_dev_ai"
    AI_STARTUPS = "ai_startups"


class Post(Base):
    __tablename__ = "posts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    category = Column(Enum(ContentCategory), nullable=False)
    status = Column(Enum(PostStatus), default=PostStatus.PENDING_APPROVAL, nullable=False)

    # Research brief
    topic = Column(String(500), nullable=False)
    source_urls = Column(JSON, default=list)
    research_brief = Column(Text)
    research_data = Column(JSON, default=dict)

    # Generated content
    instagram_caption = Column(Text)
    instagram_carousel_slides = Column(JSON, default=list)
    devto_title = Column(String(500))
    devto_body = Column(Text)
    devto_tags = Column(JSON, default=list)

    # SEO
    hashtags = Column(JSON, default=list)
    optimized_title = Column(String(500))

    # Image
    image_prompt = Column(Text)
    image_url = Column(String(1000))
    image_public_url = Column(String(1000))

    # Publishing
    instagram_post_id = Column(String(200))
    instagram_post_url = Column(String(500))
    devto_article_id = Column(String(200))
    devto_article_url = Column(String(500))

    # Approval
    approved_by = Column(String(100))
    approval_note = Column(Text)
    approved_at = Column(DateTime)

    # Verification
    verification_score = Column(Integer)

    # Telegram message tracking
    telegram_message_id = Column(Integer)

    # Timestamps
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    published_at = Column(DateTime)

    def __repr__(self) -> str:
        return f"<Post(id={self.id}, category={self.category}, status={self.status}, topic='{self.topic[:50]}')>"


class TopicSelection(Base):
    __tablename__ = "topic_selections"

    id = Column(Integer, primary_key=True, autoincrement=True)
    category = Column(Enum(ContentCategory), nullable=False)
    candidates = Column(JSON, nullable=False)
    raw_data = Column(JSON, default=dict)
    telegram_message_id = Column(Integer)
    selected_index = Column(Integer, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return f"<TopicSelection(id={self.id}, category={self.category}, selected={self.selected_index})>"
