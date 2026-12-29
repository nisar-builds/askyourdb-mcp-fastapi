"""MCP server, called in-process through the MCP client (no network)."""

import pytest
from mcp import Client

from askyourdb.db import make_engine
from askyourdb.mcp_server import create_mcp_server
from askyourdb.policy import load_policy
from askyourdb.tools import DatabaseTools
from tests.conftest import N_ORDERS

TOOLS = {"list_tables", "describe_table", "sample_rows", "run_query", "explain_query"}


@pytest.fixture
async def server(seeded_sqlite):
    engine = make_engine(seeded_sqlite)
    tools = DatabaseTools(engine, load_policy("config/policy.toml"))
    yield create_mcp_server(lambda: tools)
    await engine.dispose()


# The client is opened inside each test: its cancel scope must close in the task that opened it.


async def test_lists_the_tools(server):
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert set(tools) == TOOLS
        for tool in tools.values():
            assert tool.description and len(tool.description) > 40, tool.name
            assert tool.annotations.read_only_hint is True
            assert tool.annotations.destructive_hint is False


async def test_tool_schemas(server):
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        sample = tools["sample_rows"].input_schema["properties"]["n"]
        assert (sample["minimum"], sample["maximum"]) == (1, 5)
        assert tools["run_query"].input_schema["required"] == ["sql"]
        assert "rows" in tools["run_query"].output_schema["properties"]


async def test_run_query(server):
    async with Client(server) as client:
        result = await client.call_tool("run_query", {"sql": "SELECT count(*) AS n FROM orders"})
        assert not result.is_error
        assert result.structured_content["rows"] == [[N_ORDERS]]
        assert "LIMIT" in result.structured_content["sql"]


async def test_run_query_masks_pii(server):
    async with Client(server) as client:
        result = await client.call_tool("run_query", {"sql": "SELECT email FROM customers LIMIT 2"})
        assert result.structured_content["rows"] == [["[masked]"], ["[masked]"]]


async def test_blocked_query_returns_a_tool_error(server):
    async with Client(server) as client:
        result = await client.call_tool("run_query", {"sql": "DROP TABLE orders"})
        assert result.is_error
        text = result.content[0].text
        assert "not_a_select" in text and "Traceback" not in text


async def test_unknown_table_returns_a_tool_error(server):
    async with Client(server) as client:
        result = await client.call_tool("describe_table", {"table": "query_log"})
        assert result.is_error
        assert "table_not_allowed" in result.content[0].text


async def test_sample_rows_rejects_n_over_five(server):
    async with Client(server) as client:
        result = await client.call_tool("sample_rows", {"table": "orders", "n": 9})
        assert result.is_error


async def test_sample_rows(server):
    async with Client(server) as client:
        result = await client.call_tool("sample_rows", {"table": "categories", "n": 2})
        assert result.structured_content["row_count"] == 2


async def test_describe_and_list(server):
    async with Client(server) as client:
        listed = await client.call_tool("list_tables", {})
        names = [t["name"] for t in listed.structured_content["result"]]
        assert "orders" in names and "query_log" not in names
        described = await client.call_tool("describe_table", {"table": "customers"})
        columns = {c["name"]: c for c in described.structured_content["columns"]}
        assert columns["email"]["masked"]


async def test_explain_query(server):
    async with Client(server) as client:
        result = await client.call_tool("explain_query", {"sql": "SELECT * FROM orders WHERE id = 1"})
        assert not result.is_error
        assert result.structured_content["plan"]


async def test_schema_resource(server):
    async with Client(server) as client:
        resources = (await client.list_resources()).resources
        assert [str(r.uri) for r in resources] == ["schema://summary"]
        content = (await client.read_resource("schema://summary")).contents[0]
        assert content.mime_type == "text/markdown"
        assert "## orders" in content.text


async def test_analyze_question_prompt(server):
    async with Client(server) as client:
        prompts = (await client.list_prompts()).prompts
        assert [p.name for p in prompts] == ["analyze_question"]
        result = await client.get_prompt("analyze_question", {"question": "Top 5 cities by revenue last quarter?"})
        text = result.messages[0].content.text
        assert "Top 5 cities by revenue last quarter?" in text
        assert "run_query" in text
