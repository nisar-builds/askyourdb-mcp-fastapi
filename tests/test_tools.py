"""Shared database tools, run against the seeded SQLite file."""

import json

import pytest
from sqlalchemy import select

from askyourdb.db import make_engine
from askyourdb.errors import ToolError
from askyourdb.models import QueryLog
from askyourdb.policy import load_policy
from askyourdb.safety import QueryBlocked
from askyourdb.tools import DatabaseTools
from tests.conftest import N_ORDERS


@pytest.fixture
async def tools(seeded_sqlite):
    engine = make_engine(seeded_sqlite)
    yield DatabaseTools(engine, load_policy("config/policy.toml"), log_engine=engine)
    await engine.dispose()


async def last_log(tools: DatabaseTools) -> QueryLog:
    async with tools.log_engine.connect() as conn:
        row = (await conn.execute(select(QueryLog).order_by(QueryLog.id.desc()).limit(1))).one()
    return row


# --- schema tools --------------------------------------------------------------------


async def test_list_tables_shows_only_allowed_tables(tools):
    names = [t["name"] for t in await tools.list_tables()]
    assert names == sorted(["categories", "customers", "order_items", "orders", "payments", "products", "returns"])
    assert "query_log" not in names


async def test_describe_table(tools):
    info = await tools.describe_table("orders")
    assert info["table"] == "orders"
    assert {"id", "customer_id", "total_amount"} <= {c["name"] for c in info["columns"]}
    assert info["primary_key"] == ["id"]
    assert {"column": "customer_id", "references": "customers.id"} in info["foreign_keys"]


async def test_describe_table_marks_masked_columns(tools):
    columns = {c["name"]: c for c in (await tools.describe_table("customers"))["columns"]}
    assert columns["email"]["masked"] and columns["phone"]["masked"]
    assert not columns["city"]["masked"]


@pytest.mark.parametrize("name", ["query_log", "alembic_version", "nope", "orders; drop table orders"])
async def test_describe_unknown_table(tools, name):
    with pytest.raises(ToolError) as info:
        await tools.describe_table(name)
    assert info.value.code == "table_not_allowed"


async def test_schema_summary(tools):
    summary = await tools.schema_summary()
    assert "## orders" in summary
    assert "- email" in summary and "[masked]" in summary
    assert "-> customers.id" in summary
    assert "query_log" not in summary
    assert summary == await tools.schema_summary()  # stable, so it caches in prompts


# --- run_query -----------------------------------------------------------------------


async def test_run_query(tools):
    result = await tools.run_query("SELECT count(*) AS n FROM orders")
    assert result.columns == ["n"]
    assert result.rows == [[N_ORDERS]]
    assert result.row_count == 1 and not result.truncated
    assert "LIMIT" in result.sql


async def test_default_limit_is_applied(tools):
    result = await tools.run_query("SELECT id FROM orders")
    assert result.row_count == result.limit == 200


async def test_results_are_json_ready(tools):
    result = await tools.run_query("SELECT id, order_date, total_amount, status FROM orders LIMIT 3")
    json.dumps(result.model_dump())
    order_id, order_date, total, status = result.rows[0]
    assert isinstance(order_id, int) and isinstance(total, float)
    assert isinstance(order_date, str) and isinstance(status, str)


async def test_pii_is_masked_in_results(tools):
    result = await tools.run_query("SELECT first_name, email, phone FROM customers LIMIT 5")
    assert result.masked_columns == ["customers.email", "customers.phone"]
    assert all(row[1] == "[masked]" and row[2] == "[masked]" for row in result.rows)
    assert all(row[0] != "[masked]" for row in result.rows)


async def test_successful_query_is_logged(tools):
    result = await tools.run_query("SELECT id FROM orders LIMIT 7", source="agent")
    log = await last_log(tools)
    assert (log.source, log.status, log.row_count) == ("agent", "ok", 7)
    assert log.executed_sql == result.sql
    assert log.duration_ms is not None


async def test_blocked_query_is_raised_and_logged(tools):
    with pytest.raises(QueryBlocked) as info:
        await tools.run_query("DELETE FROM orders")
    assert info.value.code == "not_a_select"
    log = await last_log(tools)
    assert (log.status, log.sql_text) == ("blocked", "DELETE FROM orders")
    assert "SELECT" in log.reason
    assert (await tools.run_query("SELECT count(*) FROM orders")).rows == [[N_ORDERS]]


async def test_database_error_is_reported_cleanly(tools):
    # date_trunc exists in Postgres but not SQLite, so this passes the validator and fails in the database.
    with pytest.raises(ToolError) as info:
        await tools.run_query("SELECT date_trunc('month', order_date) FROM orders")
    assert info.value.code == "query_error"
    assert "Traceback" not in info.value.message
    assert (await last_log(tools)).status == "error"


async def test_large_results_are_truncated(seeded_sqlite):
    engine = make_engine(seeded_sqlite)
    policy = load_policy("config/policy.toml")
    policy.limits.max_result_bytes = 2_000
    try:
        result = await DatabaseTools(engine, policy).run_query("SELECT * FROM orders LIMIT 500")
    finally:
        await engine.dispose()
    assert result.truncated
    assert 0 < result.row_count < 500


# --- sample_rows and explain_query ----------------------------------------------------


async def test_sample_rows(tools):
    result = await tools.sample_rows("products", 3)
    assert result.row_count == 3
    assert "name" in result.columns


async def test_sample_rows_masks_pii(tools):
    result = await tools.sample_rows("customers", 2)
    email = result.columns.index("email")
    assert {row[email] for row in result.rows} == {"[masked]"}


@pytest.mark.parametrize("n", [0, 6, -1, 100])
async def test_sample_rows_rejects_bad_n(tools, n):
    with pytest.raises(ToolError) as info:
        await tools.sample_rows("orders", n)
    assert info.value.code == "invalid_argument"


async def test_sample_rows_rejects_unknown_table(tools):
    with pytest.raises(ToolError) as info:
        await tools.sample_rows("query_log", 2)
    assert info.value.code == "table_not_allowed"


async def test_explain_query(tools):
    result = await tools.explain_query("SELECT * FROM orders WHERE customer_id = 5")
    assert result.plan
    assert "LIMIT" in result.sql


async def test_explain_uses_the_same_safety_rules(tools):
    with pytest.raises(QueryBlocked):
        await tools.explain_query("DELETE FROM orders")
