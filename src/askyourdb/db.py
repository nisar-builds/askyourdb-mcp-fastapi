from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from askyourdb.config import get_settings


def make_engine(url: str) -> AsyncEngine:
    engine = create_async_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        _enable_sqlite_foreign_keys(engine.sync_engine)
    return engine


def _enable_sqlite_foreign_keys(engine: Engine) -> None:
    # SQLite ignores foreign keys unless asked per connection.
    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn, _record) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


@lru_cache
def reader_engine() -> AsyncEngine:
    """Engine for the read-only role."""
    return make_engine(get_settings().database_url)


@lru_cache
def app_engine() -> AsyncEngine:
    """Engine for the owner role (history, query log, seeding)."""
    return make_engine(get_settings().app_database_url)


def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def app_session() -> AsyncIterator[AsyncSession]:
    async with session_factory(app_engine())() as session:
        yield session
