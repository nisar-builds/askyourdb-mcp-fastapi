"""Checks against the real Postgres container.

docker compose up -d db
uv run alembic upgrade head
uv run askyourdb-seed --reset
uv run pytest -m pg
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from askyourdb.config import get_settings
from askyourdb.db import make_engine
from askyourdb.models import RETAIL_TABLES

pytestmark = pytest.mark.pg


@pytest.fixture
async def reader():
    engine = make_engine(get_settings().database_url)
    yield engine
    await engine.dispose()


@pytest.fixture
async def owner():
    engine = make_engine(get_settings().app_database_url)
    yield engine
    await engine.dispose()


async def scalar(engine, sql: str, autocommit: bool = False):
    async with engine.connect() as conn:
        if autocommit:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        return (await conn.execute(text(sql))).scalar()


async def test_seeded_data_is_present(reader):
    assert await scalar(reader, "SELECT count(*) FROM orders") > 0
    assert await scalar(reader, "SELECT count(*) FROM categories") == 10


@pytest.mark.parametrize("table", RETAIL_TABLES)
async def test_reader_can_select_every_retail_table(reader, table):
    assert await scalar(reader, f"SELECT count(*) FROM {table}") >= 0


async def test_reader_sessions_are_read_only(reader):
    assert await scalar(reader, "SHOW default_transaction_read_only") == "on"
    with pytest.raises(DBAPIError, match="read-only transaction"):
        await scalar(reader, "DELETE FROM orders")


async def test_reader_has_no_write_privileges_even_in_a_read_write_session(reader):
    # Turning off the read-only default is allowed, but the role still has no grants.
    async with reader.connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn.execute(text("SET default_transaction_read_only = off"))
        with pytest.raises(DBAPIError, match="permission denied for table orders"):
            await conn.execute(text("UPDATE orders SET status = 'cancelled'"))
        with pytest.raises(DBAPIError, match="permission denied for schema public"):
            await conn.execute(text("CREATE TABLE sneaky (x int)"))


@pytest.mark.parametrize("table", ["query_log", "ask_history", "alembic_version"])
async def test_reader_cannot_see_app_tables(reader, table):
    with pytest.raises(DBAPIError, match="permission denied"):
        await scalar(reader, f"SELECT count(*) FROM {table}")


async def test_statement_timeout_is_five_seconds(reader):
    assert await scalar(reader, "SHOW statement_timeout") == "5s"
    with pytest.raises(DBAPIError, match="statement timeout"):
        await scalar(reader, "SELECT pg_sleep(6)")


async def test_owner_is_not_affected(owner):
    assert await scalar(owner, "SHOW default_transaction_read_only") == "off"
    assert await scalar(owner, "SELECT count(*) FROM query_log") >= 0


async def test_table_comments_reach_postgres(reader):
    comment = await scalar(reader, "SELECT obj_description('orders'::regclass, 'pg_class')")
    assert comment and "orders" in comment.lower()
    column_comment = await scalar(
        reader,
        "SELECT col_description('customers'::regclass, attnum) FROM pg_attribute "
        "WHERE attrelid = 'customers'::regclass AND attname = 'email'",
    )
    assert "PII" in column_comment
