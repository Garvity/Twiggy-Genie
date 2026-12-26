"""Async SQLAlchemy 2 engine and session helpers (Supabase pooler safe)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings


def _normalize_async_url(url: str) -> str:
    """Ensure postgresql URLs use the asyncpg driver."""
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    return url


engine: AsyncEngine = create_async_engine(
    _normalize_async_url(settings.database_url),
    echo=False,
    # Avoid extra remote SELECT 1 pre-ping round-trip (~800ms on pooled Supabase).
    pool_pre_ping=False,
    pool_recycle=240,
    pool_size=10,
    max_overflow=10,
    # Required for Supabase transaction pooler (PgBouncer / Supavisor).
    connect_args={"statement_cache_size": 0},
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Yield an AsyncSession that rolls back on error and always closes."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def check_db_connection() -> bool:
    """Return True when PostgreSQL answers SELECT 1."""
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT 1"))
            return result.scalar() == 1
    except Exception:
        return False


async def dispose_db() -> None:
    """Dispose the async engine pool on application shutdown."""
    await engine.dispose()
