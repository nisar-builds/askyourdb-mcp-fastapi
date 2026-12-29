"""The shared tools against real Postgres with the read-only role. Run with: uv run pytest -m pg"""

import time

import pytest
from sqlalchemy import text

from askyourdb.config import get_settings
from askyourdb.db import make_engine
from askyourdb.errors import ToolError
from askyourdb.policy import load_policy
from askyourdb.safety import QueryBlocked
from askyourdb.tools import DatabaseTools

pytestmark = pytest.mark.pg


@pytest.fixture
async def tools():
    settings = get_settings()
    reader = make_engine(settings.database_url)
    owner = make_engine(settings.app_database_url)
    yield DatabaseTools(reader, load_policy(settings.policy_file), log_engine=owner)
    await reader.dispose()
    await owner.dispose()


async def test_catalog_has_comments_from_postgres(tools):
    info = await tools.describe_table("orders")
    assert info["comment"]
    assert all(c["comment"] for c in info["columns"])
    assert "Revenue" in (await tools.schema_summary())


async def test_top_cities_last_quarter(tools):
    result = await tools.run_query(
        """SELECT ship_city, round(sum(total_amount), 2) AS revenue FROM orders
           WHERE order_date >= date_trunc('quarter', now()) - interval '3 months'
             AND order_date < date_trunc('quarter', now()) AND status <> 'cancelled'
           GROUP BY ship_city ORDER BY revenue DESC LIMIT 5"""
    )
    assert result.columns == ["ship_city", "revenue"]
    assert result.row_count == 5
    assert result.rows[0][0] == "Karachi"


async def test_category_growth_with_window_function(tools):
    result = await tools.run_query(
        """WITH monthly AS (
             SELECT c.name AS category, date_trunc('month', o.order_date) AS month, sum(oi.line_total) AS revenue
             FROM order_items oi JOIN orders o ON o.id = oi.order_id
             JOIN products p ON p.id = oi.product_id JOIN categories c ON c.id = p.category_id
             GROUP BY 1, 2)
           SELECT category, month, revenue / NULLIF(lag(revenue) OVER (PARTITION BY category ORDER BY month), 0) - 1 AS growth
           FROM monthly ORDER BY category, month"""
    )
    assert result.row_count > 100
    assert isinstance(result.rows[0][1], str)  # timestamps come back as ISO strings


async def test_grouping_by_a_masked_column_works_in_postgres(tools):
    result = await tools.run_query("SELECT email, count(*) AS n FROM customers GROUP BY email ORDER BY email")
    assert result.rows == [["[masked]", result.rows[0][1]]]
    assert result.masked_columns == ["customers.email"]


async def test_filtering_on_a_masked_column_leaks_nothing(tools):
    result = await tools.run_query("SELECT count(*) FROM customers WHERE email LIKE '%@example.com'")
    assert result.rows == [[0]]


async def test_slow_query_is_stopped(tools):
    started = time.perf_counter()
    with pytest.raises(ToolError) as info:
        await tools.run_query("SELECT count(*) FROM order_items a CROSS JOIN order_items b")
    assert info.value.code == "timeout"
    assert time.perf_counter() - started < 8


async def test_explain_returns_a_cost(tools):
    result = await tools.explain_query("SELECT * FROM orders WHERE customer_id = 42")
    assert result.total_cost and result.total_cost > 0
    assert "orders" in result.plan


async def test_every_query_is_logged(tools):
    async with tools.log_engine.connect() as conn:
        before = (await conn.execute(text("SELECT count(*) FROM query_log"))).scalar_one()
    await tools.run_query("SELECT 1 AS one")
    with pytest.raises(QueryBlocked):
        await tools.run_query("DROP TABLE orders")
    async with tools.log_engine.connect() as conn:
        rows = (await conn.execute(text("SELECT status, row_count FROM query_log ORDER BY id DESC LIMIT 2"))).all()
        after = (await conn.execute(text("SELECT count(*) FROM query_log"))).scalar_one()
    assert after == before + 2
    assert [r[0] for r in rows] == ["blocked", "ok"]
