"""The agent loop behind POST /ask.

It uses the same DatabaseTools as the MCP server, with the tool names, descriptions
and schemas taken from the MCP server itself, so both ways in behave the same.
The model gets a fixed number of database tool calls and finishes by calling
submit_answer; the answer refers to the result of its last successful run_query.
"""

import json
import logging
import re
import time
from collections.abc import Callable
from datetime import date
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from askyourdb.errors import ToolError
from askyourdb.llm.base import LLMError, Mode, Provider, ToolCall, ToolResult, ToolSpec, Usage
from askyourdb.llm.pricing import PriceTable
from askyourdb.llm.prompts import CHART_TYPES, SUBMIT_ANSWER, system_prompt, user_message
from askyourdb.safety import QueryBlocked
from askyourdb.tools import MAX_SAMPLE_ROWS, Cell, DatabaseTools, QueryResult

logger = logging.getLogger("askyourdb.llm")

DB_TOOLS = ("list_tables", "describe_table", "sample_rows", "run_query", "explain_query")
ChartType = Literal["bar", "line", "pie", "table"]
Status = Literal["ok", "blocked", "no_answer", "refused", "error"]
DATE_NAME = re.compile(r"(date|day|week|month|quarter|year|period|_at$)", re.IGNORECASE)
ISO_DATE = re.compile(r"^\d{4}-\d{2}(-\d{2})?")
MAX_PIE_SLICES = 8


class TokenUsage(BaseModel):
    input_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0

    @classmethod
    def of(cls, usage: Usage) -> "TokenUsage":
        return cls(**usage.__dict__)


class Chart(BaseModel):
    type: ChartType = "table"
    x: str | None = None
    y: str | None = None


class ToolCallRecord(BaseModel):
    name: str
    arguments: dict[str, Any]
    status: Literal["ok", "blocked", "error", "skipped"]
    code: str | None = None
    message: str | None = None
    sql: str | None = None
    row_count: int | None = None
    duration_ms: int = 0


class Problem(BaseModel):
    code: str
    message: str
    sql: str | None = None


class AgentResult(BaseModel):
    question: str
    provider: str
    model: str
    mode: Mode
    status: Status
    answer: str
    sql: str | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Cell]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    masked_columns: list[str] = Field(default_factory=list)
    chart: Chart = Field(default_factory=Chart)
    usage: TokenUsage = Field(default_factory=TokenUsage)
    cost_usd: float | None = None
    duration_ms: int = 0
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    # The safety rule that stopped a query, when no query succeeded.
    blocked: Problem | None = None
    # Set when the provider call failed.
    error: Problem | None = None


async def tool_specs_from_mcp(server: MCPServer) -> list[ToolSpec]:
    """The database tools as the MCP server describes them, plus submit_answer."""
    specs = [
        ToolSpec(t.name, t.description or "", t.input_schema) for t in await server.list_tools() if t.name in DB_TOOLS
    ]
    return [*specs, SUBMIT_ANSWER]


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def choose_chart(
    requested: str | None, x: str | None, y: str | None, columns: list[str], rows: list[list[Cell]]
) -> Chart:
    """Check the model's chart choice against the actual result and fix what doesn't fit."""
    if len(rows) < 2 or len(columns) < 2:
        return Chart()
    numeric = [c for i, c in enumerate(columns) if all(_is_number(r[i]) or r[i] is None for r in rows)]
    labels = [c for c in columns if c not in numeric]
    if not numeric:
        return Chart()

    x = x if x in columns else None
    y = y if y in numeric and y != x else None
    if x is None:
        x = labels[0] if labels else columns[0]
    if y is None:
        y = next((c for c in numeric if c != x), None)
    if y is None:
        return Chart()

    kind = requested if requested in CHART_TYPES else None
    if kind == "table":
        return Chart()
    if kind is None:
        first = rows[0][columns.index(x)]
        looks_like_time = DATE_NAME.search(x) is not None or (isinstance(first, str) and ISO_DATE.match(first))
        kind = "line" if looks_like_time else "bar"
    if kind == "pie" and len(rows) > MAX_PIE_SLICES:
        kind = "bar"
    return Chart(type=kind, x=x, y=y)


def _arg_str(call: ToolCall, name: str) -> str:
    value = call.arguments.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ToolError("invalid_argument", f"{call.name} needs a non-empty string argument {name!r}.")
    return value


def _arg_n(call: ToolCall) -> int:
    value = call.arguments.get("n", 3)
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ToolError("invalid_argument", f"n must be an integer from 1 to {MAX_SAMPLE_ROWS}.")
    return value


class Agent:
    def __init__(
        self,
        tools: DatabaseTools,
        tool_specs: list[ToolSpec],
        prices: PriceTable,
        max_tool_calls: int = 6,
        rows_for_model: int = 50,
        today: Callable[[], date] = date.today,
    ) -> None:
        self.tools = tools
        self.tool_specs = tool_specs
        self.prices = prices
        self.max_tool_calls = max_tool_calls
        self.rows_for_model = rows_for_model
        self.today = today

    async def ask(self, question: str, provider: Provider, mode: Mode = "normal") -> AgentResult:
        started = time.perf_counter()
        system = system_prompt(await self.tools.schema_summary())
        conversation = provider.start(system, self.tool_specs, user_message(question, self.today().isoformat()), mode)

        usage = Usage()
        costs: list[float | None] = []
        model = provider.model_for(mode)
        records: list[ToolCallRecord] = []
        final: QueryResult | None = None
        last_blocked: Problem | None = None
        submitted: dict[str, Any] | None = None
        text_answer = ""
        error: Problem | None = None
        refused = False
        db_calls = 0
        # Each model turn uses at least one tool call or ends the loop; the margin
        # covers turns that only hit the budget limit.
        max_turns = self.max_tool_calls + 3

        try:
            turn = await conversation.send()
            for turn_number in range(1, max_turns + 1):
                usage += turn.usage
                costs.append(self.prices.cost(turn.model, turn.usage))
                model = turn.model
                if not turn.tool_calls:
                    text_answer = turn.text
                    break

                results: list[ToolResult] = []
                for call in turn.tool_calls:
                    if call.name == SUBMIT_ANSWER.name:
                        submitted = call.arguments
                        results.append(ToolResult(call.id, "Answer received."))
                        continue
                    if call.name in DB_TOOLS and db_calls >= self.max_tool_calls:
                        message = f"Tool budget used up ({self.max_tool_calls} calls). Call submit_answer now."
                        results.append(ToolResult(call.id, message, is_error=True))
                        records.append(ToolCallRecord(name=call.name, arguments=call.arguments, status="skipped"))
                        continue
                    if call.name in DB_TOOLS:
                        db_calls += 1
                    result, record, query = await self._run_tool(call)
                    results.append(result)
                    records.append(record)
                    if query is not None:
                        final = query
                    elif record.status == "blocked" and call.name == "run_query":
                        last_blocked = Problem(
                            code=record.code or "blocked", message=record.message or "", sql=record.sql
                        )

                if submitted is not None or turn_number == max_turns:
                    break
                note = None
                if db_calls >= self.max_tool_calls:
                    note = "You have used all your database tool calls. Call submit_answer now with what you have."
                turn = await conversation.send(results, note)
        except LLMError as e:
            refused = e.code == "refused"
            error = Problem(code=e.code, message=e.message)
            logger.warning("llm call failed provider=%s code=%s: %s", provider.name, e.code, e.message)

        answer = ""
        chart = Chart()
        if submitted is not None:
            answer = str(submitted.get("answer") or "").strip()
            if final is not None:
                chart = choose_chart(
                    submitted.get("chart_type"), submitted.get("x"), submitted.get("y"), final.columns, final.rows
                )
        if not answer:
            answer = text_answer
        if not answer and final is not None and error is None:
            chart = choose_chart(None, None, None, final.columns, final.rows)

        status: Status
        if refused:
            status = "refused"
            answer = answer or "The model declined to answer this question."
        elif error is not None:
            status = "error"
        elif final is not None:
            status = "ok"
        elif last_blocked is not None:
            status = "blocked"
        elif answer:
            status = "ok"
        else:
            status = "no_answer"
            answer = "No answer: the model stopped without a result. Try rephrasing the question."

        return AgentResult(
            question=question,
            provider=provider.name,
            model=model,
            mode=mode,
            status=status,
            answer=answer,
            sql=final.sql if final else None,
            columns=final.columns if final else [],
            rows=final.rows if final else [],
            row_count=final.row_count if final else 0,
            truncated=final.truncated if final else False,
            masked_columns=final.masked_columns if final else [],
            chart=chart,
            usage=TokenUsage.of(usage),
            cost_usd=None if any(c is None for c in costs) else round(sum(c for c in costs if c is not None), 6),
            duration_ms=int((time.perf_counter() - started) * 1000),
            tool_calls=records,
            blocked=last_blocked if final is None and status == "blocked" else None,
            error=error if not refused else None,
        )

    async def _run_tool(self, call: ToolCall) -> tuple[ToolResult, ToolCallRecord, QueryResult | None]:
        started = time.perf_counter()
        sql = call.arguments.get("sql") if isinstance(call.arguments.get("sql"), str) else None

        def record(status, code=None, message=None, row_count=None, executed_sql=None) -> ToolCallRecord:
            return ToolCallRecord(
                name=call.name,
                arguments=call.arguments,
                status=status,
                code=code,
                message=message,
                sql=executed_sql or sql,
                row_count=row_count,
                duration_ms=int((time.perf_counter() - started) * 1000),
            )

        if call.parse_error:
            message = f"Arguments were not valid JSON: {call.parse_error}"
            return (
                ToolResult(call.id, f"invalid_argument: {message}", True),
                record("error", "invalid_argument", message),
                None,
            )
        if call.name not in DB_TOOLS:
            message = f"Unknown tool {call.name!r}. Available: {', '.join([*DB_TOOLS, SUBMIT_ANSWER.name])}."
            return ToolResult(call.id, f"unknown_tool: {message}", True), record("error", "unknown_tool", message), None

        try:
            if call.name == "list_tables":
                payload: Any = await self.tools.list_tables()
            elif call.name == "describe_table":
                payload = await self.tools.describe_table(_arg_str(call, "table"))
            elif call.name == "explain_query":
                payload = (await self.tools.explain_query(_arg_str(call, "sql"), source="agent")).model_dump()
            elif call.name == "sample_rows":
                result = await self.tools.sample_rows(_arg_str(call, "table"), _arg_n(call), source="agent")
                return (
                    ToolResult(call.id, self._result_for_model(result)),
                    record("ok", row_count=result.row_count),
                    None,
                )
            else:
                result = await self.tools.run_query(_arg_str(call, "sql"), source="agent")
                return (
                    ToolResult(call.id, self._result_for_model(result)),
                    record("ok", row_count=result.row_count, executed_sql=result.sql),
                    result,
                )
        except QueryBlocked as e:
            return ToolResult(call.id, str(e), True), record("blocked", e.code, e.message), None
        except ToolError as e:
            return ToolResult(call.id, str(e), True), record("error", e.code, e.message), None
        return ToolResult(call.id, json.dumps(payload, ensure_ascii=False, default=str)), record("ok"), None

    def _result_for_model(self, result: QueryResult) -> str:
        shown = result.rows[: self.rows_for_model]
        payload: dict[str, Any] = {
            "columns": result.columns,
            "rows": shown,
            "row_count": result.row_count,
            "sql": result.sql,
        }
        if len(shown) < result.row_count:
            payload["note"] = f"Showing the first {len(shown)} of {result.row_count} rows; the user sees all of them."
        if result.truncated:
            payload["truncated"] = True
        if result.masked_columns:
            payload["masked_columns"] = result.masked_columns
        return json.dumps(payload, ensure_ascii=False)
