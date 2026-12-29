"""The agent loop, driven by the scripted fake provider against the seeded SQLite file."""

import json
from datetime import date

import pytest

from askyourdb.db import make_engine
from askyourdb.llm.agent import Agent, choose_chart, tool_specs_from_mcp
from askyourdb.llm.base import LLMError, ToolCall, Usage
from askyourdb.llm.fake import FakeProvider, call, turn
from askyourdb.llm.pricing import Price, PriceTable
from askyourdb.mcp_server import create_mcp_server
from askyourdb.policy import load_policy
from askyourdb.tools import DatabaseTools

PRICES = PriceTable(models={"fake-model": Price(input=1.0, cache_write=1.25, cache_read=0.1, output=5.0)})
CITY_REVENUE = (
    "SELECT ship_city, SUM(total_amount) AS revenue FROM orders "
    "WHERE status <> 'cancelled' GROUP BY ship_city ORDER BY revenue DESC LIMIT 5"
)


def submit(answer="Karachi is first.", chart_type="bar", x="ship_city", y="revenue") -> ToolCall:
    return call("submit_answer", answer=answer, chart_type=chart_type, x=x, y=y)


@pytest.fixture
async def tools(seeded_sqlite):
    engine = make_engine(seeded_sqlite)
    yield DatabaseTools(engine, load_policy("config/policy.toml"), log_engine=engine)
    await engine.dispose()


@pytest.fixture
async def agent(tools):
    specs = await tool_specs_from_mcp(create_mcp_server(lambda: tools))
    return Agent(tools, specs, PRICES, max_tool_calls=6, rows_for_model=3, today=lambda: date(2026, 12, 29))


async def test_tool_specs_come_from_the_mcp_server(agent):
    names = [s.name for s in agent.tool_specs]
    assert names == ["list_tables", "describe_table", "sample_rows", "run_query", "explain_query", "submit_answer"]
    sample = next(s for s in agent.tool_specs if s.name == "sample_rows")
    assert sample.input_schema["properties"]["n"]["maximum"] == 5
    run_query = next(s for s in agent.tool_specs if s.name == "run_query")
    assert "masked" in run_query.description and not run_query.description.startswith(" ")


async def test_answers_with_the_last_successful_query(agent):
    provider = FakeProvider([turn(call("run_query", sql=CITY_REVENUE)), turn(submit())])
    result = await agent.ask("Top 5 cities by revenue", provider)

    assert result.status == "ok"
    assert result.answer == "Karachi is first."
    assert result.columns == ["ship_city", "revenue"]
    assert result.row_count == 5 and result.rows[0][0] == "Karachi"
    assert "SUM(orders.total_amount)" in result.sql  # the rewritten SQL that actually ran
    assert result.chart.model_dump() == {"type": "bar", "x": "ship_city", "y": "revenue"}
    assert [(t.name, t.status) for t in result.tool_calls] == [("run_query", "ok")]
    assert result.blocked is None and result.error is None


async def test_system_prompt_has_schema_and_question_has_date(agent):
    provider = FakeProvider([turn(text="Hello")])
    await agent.ask("kitne orders hain?", provider)
    conversation = provider.conversations[0]
    assert "## orders" in conversation.system and "Roman Urdu" in conversation.system
    assert "2026" not in conversation.system  # nothing that changes per day, so it stays cached
    assert conversation.question == "Today is 2026-12-29.\n\nQuestion: kitne orders hain?"


async def test_usage_and_cost_add_up_over_turns(agent):
    usage = Usage(input_tokens=1000, cache_write_tokens=0, cache_read_tokens=2000, output_tokens=100)
    provider = FakeProvider([turn(call("run_query", sql=CITY_REVENUE), usage=usage), turn(submit(), usage=usage)])
    result = await agent.ask("q", provider)
    assert result.usage.model_dump() == {
        "input_tokens": 2000,
        "cache_write_tokens": 0,
        "cache_read_tokens": 4000,
        "output_tokens": 200,
    }
    # 2000 * $1 + 4000 * $0.10 + 200 * $5 per million
    assert result.cost_usd == pytest.approx((2000 * 1.0 + 4000 * 0.1 + 200 * 5.0) / 1_000_000)


async def test_cost_is_unknown_for_unpriced_model(agent):
    provider = FakeProvider([turn(text="Hi", model="some-new-model")])
    result = await agent.ask("q", provider)
    assert result.cost_usd is None
    assert result.model == "some-new-model"


async def test_blocked_query_goes_back_to_the_model_which_fixes_it(agent):
    def fixed(results):
        # The model sees the safety rule that stopped the first query.
        assert results[0].is_error and "column_not_allowed" in results[0].content
        return turn(call("run_query", sql="SELECT city, COUNT(*) AS customers FROM customers GROUP BY city"))

    provider = FakeProvider(
        [turn(call("run_query", sql="SELECT password FROM customers")), fixed, turn(submit(x="city", y="customers"))]
    )
    result = await agent.ask("customers per city", provider)

    assert result.status == "ok"
    assert [(t.name, t.status, t.code) for t in result.tool_calls] == [
        ("run_query", "blocked", "column_not_allowed"),
        ("run_query", "ok", None),
    ]
    assert result.blocked is None
    assert result.chart.x == "city"


async def test_delete_is_blocked_and_reason_is_returned(agent):
    def explain(results):
        assert "not_a_select" in results[0].content
        return turn(call("submit_answer", answer="I can't delete data: read-only.", chart_type="table", x="", y=""))

    provider = FakeProvider([turn(call("run_query", sql="DELETE FROM orders")), explain])
    result = await agent.ask("Delete all orders", provider)

    assert result.status == "blocked"
    assert result.blocked.code == "not_a_select"
    assert result.blocked.sql == "DELETE FROM orders"
    assert result.answer.startswith("I can't delete")
    assert result.sql is None and result.rows == []
    assert result.chart.type == "table"


async def test_tool_budget_is_enforced(agent):
    looping = [turn(call("run_query", call_id=f"c{i}", sql="SELECT 1 AS one")) for i in range(9)]
    provider = FakeProvider(looping)
    result = await agent.ask("loop forever", provider)

    statuses = [t.status for t in result.tool_calls]
    assert statuses.count("ok") == 6
    assert "skipped" in statuses
    conversation = provider.conversations[0]
    assert any("used all your database tool calls" in n for n in conversation.notes)
    # The over-budget call gets an error result, not a database round trip.
    assert any(r.is_error and "budget" in r.content for results in conversation.received for r in results)


async def test_several_tool_calls_in_one_turn(agent):
    provider = FakeProvider(
        [
            turn(call("list_tables", call_id="a"), call("describe_table", call_id="b", table="orders")),
            turn(call("run_query", sql=CITY_REVENUE)),
            turn(submit()),
        ]
    )
    result = await agent.ask("q", provider)
    results = provider.conversations[0].received[1]
    assert [r.call_id for r in results] == ["a", "b"]
    assert "customers" in results[0].content and '"table": "orders"' in results[1].content
    assert result.status == "ok"


async def test_model_sees_only_first_rows(agent):
    provider = FakeProvider(
        [turn(call("run_query", sql="SELECT id FROM orders ORDER BY id LIMIT 10")), turn(submit(chart_type="table"))]
    )
    result = await agent.ask("q", provider)
    sent = json.loads(provider.conversations[0].received[1][0].content)
    assert len(sent["rows"]) == 3 and sent["row_count"] == 10
    assert "first 3 of 10" in sent["note"]
    assert result.row_count == 10  # the user still gets everything


async def test_pii_stays_masked(agent):
    provider = FakeProvider([turn(call("run_query", sql="SELECT email, city FROM customers")), turn(submit())])
    result = await agent.ask("emails", provider)
    assert result.masked_columns == ["customers.email"]
    assert {row[0] for row in result.rows} == {"[masked]"}


async def test_bad_arguments_unknown_tools_and_bad_json(agent):
    provider = FakeProvider(
        [
            turn(
                call("run_query", call_id="a"),
                call("drop_everything", call_id="b"),
                ToolCall("c", "run_query", {}, parse_error="Expecting value"),
                call("sample_rows", call_id="d", table="orders", n=50),
            ),
            turn(text="Gave up."),
        ]
    )
    result = await agent.ask("q", provider)
    results = provider.conversations[0].received[1]
    assert all(r.is_error for r in results)
    assert [t.code for t in result.tool_calls] == [
        "invalid_argument",
        "unknown_tool",
        "invalid_argument",
        "invalid_argument",
    ]
    assert result.answer == "Gave up."


async def test_plain_text_answer_without_tools(agent):
    result = await agent.ask("hi", FakeProvider([turn(text="Ask me about orders.")]))
    assert result.status == "ok"
    assert result.answer == "Ask me about orders."
    assert result.tool_calls == []


async def test_provider_error_keeps_usage_so_far(agent):
    provider = FakeProvider(
        [turn(call("run_query", sql=CITY_REVENUE)), LLMError("rate_limited", "Slow down.", "fake", 429)]
    )
    result = await agent.ask("q", provider)
    assert result.status == "error"
    assert result.error.code == "rate_limited"
    assert result.usage.output_tokens == 100
    assert result.sql is not None  # the query that ran before the failure


async def test_refusal(agent):
    result = await agent.ask("q", FakeProvider([LLMError("refused", "declined", "fake")]))
    assert result.status == "refused"
    assert result.error is None
    assert "declined" in result.answer


async def test_no_answer_when_model_says_nothing(agent):
    result = await agent.ask("q", FakeProvider([turn(text="")]))
    assert result.status == "no_answer"
    assert result.answer


async def test_hard_mode_uses_hard_model(agent):
    provider = FakeProvider([turn(text="ok", model="fake-model-hard")])
    result = await agent.ask("q", provider, mode="hard")
    assert provider.conversations[0].model == "fake-model-hard"
    assert result.mode == "hard" and result.model == "fake-model-hard"


# --- chart choice ----------------------------------------------------------------------

ROWS = [["Karachi", 10.0], ["Lahore", 8.0], ["Islamabad", 5.0]]


@pytest.mark.parametrize(
    ("requested", "x", "y", "columns", "rows", "expected"),
    [
        ("bar", "city", "revenue", ["city", "revenue"], ROWS, ("bar", "city", "revenue")),
        ("pie", "city", "revenue", ["city", "revenue"], ROWS, ("pie", "city", "revenue")),
        ("pie", "city", "revenue", ["city", "revenue"], ROWS * 3, ("bar", "city", "revenue")),
        ("bar", "nope", "also_nope", ["city", "revenue"], ROWS, ("bar", "city", "revenue")),
        ("bar", "city", "city", ["city", "revenue"], ROWS, ("bar", "city", "revenue")),
        ("table", "city", "revenue", ["city", "revenue"], ROWS, ("table", None, None)),
        ("bar", "city", "revenue", ["city", "revenue"], ROWS[:1], ("table", None, None)),
        ("bar", "a", "b", ["a", "b"], [["x", "y"], ["z", "w"]], ("table", None, None)),
        (
            None,
            None,
            None,
            ["month", "revenue"],
            [["2026-01-01", 1.0], ["2026-02-01", 2.0]],
            ("line", "month", "revenue"),
        ),
        ("histogram", None, None, ["city", "revenue"], ROWS, ("bar", "city", "revenue")),
    ],
)
def test_choose_chart(requested, x, y, columns, rows, expected):
    chart = choose_chart(requested, x, y, columns, rows)
    assert (chart.type, chart.x, chart.y) == expected
