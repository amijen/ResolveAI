"""Async SQLAlchemy engine/session. SQLite is supported for offline tests, Postgres in real deployments."""
from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


_engine: AsyncEngine | None = None
_maker: async_sessionmaker[AsyncSession] | None = None


def init_engine(url: str) -> AsyncEngine:
    global _engine, _maker
    if url.startswith("sqlite"):
        kw: dict = {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}
    else:
        kw = {"pool_pre_ping": True, "pool_size": 10, "max_overflow": 10}
    _engine = create_async_engine(url, **kw)
    _maker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def maker() -> async_sessionmaker[AsyncSession]:
    assert _maker is not None, "init_engine() not called"
    return _maker


async def get_session() -> AsyncIterator[AsyncSession]:
    async with maker()() as s:
        yield s


async def create_all() -> None:
    from app.models import db  # noqa: F401  (register tables)
    assert _engine is not None
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def dispose() -> None:
    if _engine is not None:
        await _engine.dispose()
