"""The agent and ask_history on real Postgres. Run with: uv run pytest -m pg"""

from datetime import date

import pytest
from sqlalchemy import delete

from askyourdb import history
from askyourdb.config import get_settings
from askyourdb.db import make_engine
from askyourdb.llm.agent import Agent, tool_specs_from_mcp
from askyourdb.llm.fake import FakeProvider, call, turn
from askyourdb.llm.pricing import load_prices
from askyourdb.mcp_server import create_mcp_server
from askyourdb.models import AskHistory
from askyourdb.policy import load_policy
from askyourdb.tools import DatabaseTools

pytestmark = pytest.mark.pg

# Last three full months against the first quarter of the year. The first and last
# months of the data are partial, so comparing single months would be noise.
FASTEST_CATEGORY = """
SELECT c.name AS category,
       round(
         sum(oi.line_total) FILTER (WHERE o.order_date >= date_trunc('month', now()) - interval '3 months'
                                      AND o.order_date < date_trunc('month', now()))
         / sum(oi.line_total) FILTER (WHERE o.order_date >= date_trunc('year', now())
                                        AND o.order_date < date_trunc('year', now()) + interval '3 months'),
         2) AS growth
FROM order_items oi
JOIN orders o ON o.id = oi.order_id
JOIN products p ON p.id = oi.product_id
JOIN categories c ON c.id = p.category_id
WHERE o.status <> 'cancelled'
GROUP BY c.name
ORDER BY growth DESC
LIMIT 5
"""


@pytest.fixture
async def engines():
    settings = get_settings()
    reader = make_engine(settings.database_url)
    owner = make_engine(settings.app_database_url)
    yield reader, owner
    await reader.dispose()
    await owner.dispose()


async def test_agent_on_postgres_and_history_round_trip(engines):
    reader, owner = engines
    tools = DatabaseTools(reader, load_policy("config/policy.toml"), log_engine=owner)
    specs = await tool_specs_from_mcp(create_mcp_server(lambda: tools))
    agent = Agent(tools, specs, load_prices("config/prices.toml"), today=lambda: date(2026, 12, 29))
    provider = FakeProvider(
        [
            turn(call("run_query", sql=FASTEST_CATEGORY), model="claude-haiku-5-5"),
            turn(
                call("submit_answer", answer="Beauty & Care grew fastest.", chart_type="bar", x="category", y="growth"),
                model="claude-haiku-5-5",
            ),
        ]
    )
    result = await agent.ask("Which product category grew fastest month over month?", provider)

    assert result.status == "ok"
    assert result.rows[0][0] == "Beauty & Care"
    assert result.chart.type == "bar"
    assert result.cost_usd and result.cost_usd > 0  # priced from config/prices.toml

    history_id = await history.save(owner, result)
    assert history_id
    try:
        entry = await history.get(owner, history_id)
        assert entry.rows == result.rows
        assert entry.cost_usd == pytest.approx(result.cost_usd)
        assert entry.usage == result.usage
        assert (await history.recent(owner, 1))[0].id == history_id
    finally:
        # Keep test runs out of the history the web app shows.
        async with owner.begin() as conn:
            await conn.execute(delete(AskHistory).where(AskHistory.id == history_id))
