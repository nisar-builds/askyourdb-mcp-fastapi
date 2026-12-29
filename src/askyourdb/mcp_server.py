"""MCP server: the shared database tools, exposed to any MCP client.

Two ways to run it:
  - Streamable HTTP at /mcp, as part of the FastAPI app (see main.py)
  - stdio for local clients such as Claude Desktop:  uv run askyourdb-mcp
"""

import inspect
import logging
import sys
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError as MCPToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from askyourdb import __version__
from askyourdb.errors import ToolError
from askyourdb.tools import MAX_SAMPLE_ROWS, DatabaseTools, ExplainResult, QueryResult, get_tools

INSTRUCTIONS = """\
Read-only access to a retail business database (customers, products, orders, payments, returns) in PostgreSQL.
Start with the schema://summary resource or list_tables / describe_table, then answer questions with run_query.
Every query is checked before it runs: one SELECT only, allowed tables and columns only, personal data
(email, phone) comes back masked, and results are capped. If a query is blocked, the error says which rule
it broke; fix the query and try again.
"""

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


async def _call[T](action: Awaitable[T]) -> T:
    """Turn our errors into MCP tool errors: the client sees code and message, never a traceback."""
    try:
        return await action
    except ToolError as e:
        raise MCPToolError(f"{e.code}: {e.message}") from e


def create_mcp_server(tools: Callable[[], DatabaseTools] = get_tools) -> MCPServer:
    """Build the server. `tools` is a factory so tests can point it at another database."""
    mcp = MCPServer("askyourdb", title="AskYourDB", version=__version__, instructions=INSTRUCTIONS)

    def read_only_tool(title: str):
        # The SDK sends docstrings as-is; dedent them so the model doesn't see stray indentation.
        def register(fn):
            return mcp.tool(title=title, description=inspect.cleandoc(fn.__doc__ or ""), annotations=READ_ONLY)(fn)

        return register

    @read_only_tool("List tables")
    async def list_tables() -> list[dict[str, Any]]:
        """List the tables you can query, with a one-line description and column count each."""
        return await _call(tools().list_tables())

    @read_only_tool("Describe table")
    async def describe_table(
        table: Annotated[str, Field(description="Table name from list_tables, e.g. 'orders'.")],
    ) -> dict[str, Any]:
        """Show a table's columns (name, type, description), primary key and foreign keys.

        Columns with masked=true are personal data and always come back as a placeholder.
        """
        return await _call(tools().describe_table(table))

    @read_only_tool("Sample rows")
    async def sample_rows(
        table: Annotated[str, Field(description="Table name from list_tables.")],
        n: Annotated[int, Field(ge=1, le=MAX_SAMPLE_ROWS, description="Number of rows, 1 to 5.")] = 3,
    ) -> QueryResult:
        """Return a few example rows from a table, to see what the values look like."""
        return await _call(tools().sample_rows(table, n, source="mcp"))

    @read_only_tool("Run query")
    async def run_query(
        sql: Annotated[str, Field(description="One PostgreSQL SELECT (or WITH ... SELECT) statement.")],
    ) -> QueryResult:
        """Run one read-only PostgreSQL query and return the columns and rows.

        Rules, enforced before the query runs:
        - a single SELECT or WITH ... SELECT; no INSERT, UPDATE, DELETE, DDL or SET
        - only tables and columns shown by list_tables / describe_table
        - no system catalogs and no system functions such as pg_sleep
        - email and phone come back as '[masked]', also in WHERE and GROUP BY
        - LIMIT 200 is added if missing, and no more than 1000 rows come back
        - queries are stopped after 5 seconds

        The result includes the SQL that actually ran. If the query is blocked or fails, the error names the
        rule or the database error; fix the SQL and call again.
        """
        return await _call(tools().run_query(sql, source="mcp"))

    @read_only_tool("Explain query")
    async def explain_query(
        sql: Annotated[str, Field(description="The SELECT statement to explain.")],
    ) -> ExplainResult:
        """Show PostgreSQL's plan for a query without running it, with the estimated total cost.

        Useful to check that a query on a large table uses an index before running it. Same rules as run_query.
        """
        return await _call(tools().explain_query(sql, source="mcp"))

    @mcp.resource(
        "schema://summary",
        name="schema_summary",
        title="Database schema",
        description="Every table and column you can query, with descriptions and foreign keys.",
        mime_type="text/markdown",
    )
    async def schema_summary() -> str:
        return await tools().schema_summary()

    @mcp.prompt(title="Analyze a business question")
    def analyze_question(
        question: Annotated[str, Field(description="The question, in English or Roman Urdu.")],
    ) -> str:
        """Answer a business question from the database, showing the SQL and a suggested chart."""
        return (
            f"Answer this question using the AskYourDB tools:\n\n{question}\n\n"
            "1. Read the schema://summary resource (or use list_tables and describe_table) to find the right "
            "tables and columns. Check sample_rows if you are unsure what values look like.\n"
            "2. Write one PostgreSQL SELECT that answers the question. Aggregate in SQL rather than pulling raw "
            "rows. Treat 'last quarter', 'this year' and similar relative to now().\n"
            "3. Call run_query. If it is blocked or fails, read the error, fix the SQL and try again.\n"
            "4. Reply with: a short answer in the same language as the question, the final SQL, the key rows "
            "as a small table, and the chart type that fits best (bar, line, pie or table).\n"
            "Do not guess numbers that did not come from a query result."
        )

    return mcp


server = create_mcp_server()


def main() -> None:
    """stdio entry point. stdout carries the protocol, so logs go to stderr."""
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    server.run("stdio")


if __name__ == "__main__":
    main()
