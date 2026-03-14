from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy import select, update, text

from src.config import settings
from src.db.models import Base, Post, PostStatus, TopicSelection


engine = create_async_engine(settings.database_url, echo=False)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Add columns that may not exist yet on older tables
        for col, col_type in [
            ("research_data", "JSONB DEFAULT '{}'::jsonb"),
            ("verification_score", "INTEGER"),
        ]:
            try:
                await conn.execute(text(
                    f"ALTER TABLE posts ADD COLUMN IF NOT EXISTS {col} {col_type}"
                ))
            except Exception:
                pass


async def get_session() -> AsyncSession:
    async with async_session() as session:
        yield session


async def create_post(post: Post) -> Post:
    async with async_session() as session:
        session.add(post)
        await session.commit()
        await session.refresh(post)
        return post


async def get_post(post_id: int) -> Post | None:
    async with async_session() as session:
        result = await session.execute(select(Post).where(Post.id == post_id))
        return result.scalar_one_or_none()


async def update_post_status(post_id: int, status: PostStatus, **kwargs) -> Post | None:
    async with async_session() as session:
        result = await session.execute(select(Post).where(Post.id == post_id))
        post = result.scalar_one_or_none()
        if post:
            post.status = status
            for key, value in kwargs.items():
                if hasattr(post, key):
                    setattr(post, key, value)
            await session.commit()
            await session.refresh(post)
        return post


async def get_posts_by_status(status: PostStatus) -> list[Post]:
    async with async_session() as session:
        result = await session.execute(
            select(Post).where(Post.status == status).order_by(Post.created_at.desc())
        )
        return list(result.scalars().all())


async def get_recent_posts(limit: int = 50) -> list[Post]:
    async with async_session() as session:
        result = await session.execute(
            select(Post).order_by(Post.created_at.desc()).limit(limit)
        )
        return list(result.scalars().all())


# ─── TopicSelection CRUD ──────────────────────────────────────


async def create_topic_selection(ts: TopicSelection) -> TopicSelection:
    async with async_session() as session:
        session.add(ts)
        await session.commit()
        await session.refresh(ts)
        return ts


async def get_topic_selection(ts_id: int) -> TopicSelection | None:
    async with async_session() as session:
        result = await session.execute(select(TopicSelection).where(TopicSelection.id == ts_id))
        return result.scalar_one_or_none()


async def get_topic_selection_by_message_id(message_id: int) -> TopicSelection | None:
    async with async_session() as session:
        result = await session.execute(
            select(TopicSelection)
            .where(TopicSelection.telegram_message_id == message_id)
            .order_by(TopicSelection.created_at.desc())
        )
        return result.scalars().first()


async def update_topic_selection(ts_id: int, **kwargs) -> TopicSelection | None:
    async with async_session() as session:
        result = await session.execute(select(TopicSelection).where(TopicSelection.id == ts_id))
        ts = result.scalar_one_or_none()
        if ts:
            for key, value in kwargs.items():
                if hasattr(ts, key):
                    setattr(ts, key, value)
            await session.commit()
            await session.refresh(ts)
        return ts
