"""Database tools shared by the MCP server and the agent loop.

Both callers use the same DatabaseTools instance, so there is one set of rules
for what can be queried and how results come back.
"""

import asyncio
import json
import logging
import re
import time
import uuid
from datetime import date, datetime, timedelta
from datetime import time as dtime
from decimal import Decimal
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from askyourdb.catalog import Catalog, Table, reflect_catalog
from askyourdb.errors import ToolError
from askyourdb.models import QueryLog
from askyourdb.policy import Policy
from askyourdb.safety import QueryBlocked, SafeQuery, validate

logger = logging.getLogger("askyourdb.queries")

Source = Literal["mcp", "agent", "api"]
MAX_SAMPLE_ROWS = 5
SQLGLOT_DIALECTS = {"postgresql": "postgres", "sqlite": "sqlite"}


# What a result cell can be after conversion (see _json_value).
Cell = str | int | float | bool | None


class QueryResult(BaseModel):
    """Rows come back as lists in column order, which is compact for a model to read."""

    columns: list[str]
    rows: list[list[Cell]]
    row_count: int
    truncated: bool
    limit: int
    sql: str
    masked_columns: list[str]
    duration_ms: int


class ExplainResult(BaseModel):
    sql: str
    plan: str
    total_cost: float | None


def _json_value(value: Any) -> Cell:
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, float):
        return value if value == value and value not in (float("inf"), float("-inf")) else None
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime | date | dtime):
        return value.isoformat()
    if isinstance(value, timedelta):
        return value.total_seconds()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, bytes | bytearray | memoryview):
        return "<binary>"
    return str(value)


def _db_error_message(exc: DBAPIError) -> str:
    message = str(exc.orig) if exc.orig is not None else str(exc)
    message = re.sub(r"^<class '[^']+'>:\s*", "", message)
    return message.strip().splitlines()[0] if message.strip() else "database error"


def _is_timeout(exc: DBAPIError) -> bool:
    text = str(exc.orig or exc).lower()
    return "statement timeout" in text or "canceling statement" in text


class DatabaseTools:
    def __init__(self, engine: AsyncEngine, policy: Policy, log_engine: AsyncEngine | None = None) -> None:
        self.engine = engine
        self.policy = policy
        self.log_engine = log_engine
        self.dialect = SQLGLOT_DIALECTS.get(engine.dialect.name, engine.dialect.name)
        self._catalog: Catalog | None = None
        self._catalog_lock = asyncio.Lock()

    # --- schema ------------------------------------------------------------------

    async def catalog(self) -> Catalog:
        if self._catalog is None:
            async with self._catalog_lock:
                if self._catalog is None:
                    self._catalog = await reflect_catalog(self.engine, self.policy)
        return self._catalog

    async def _table(self, name: str) -> Table:
        catalog = await self.catalog()
        table = catalog.get(name.strip()) if isinstance(name, str) else None
        if table is None:
            available = ", ".join(sorted(catalog.tables))
            raise ToolError("table_not_allowed", f"Table {name!r} is not available. Available tables: {available}.")
        return table

    async def list_tables(self) -> list[dict[str, Any]]:
        catalog = await self.catalog()
        return [{"name": t.name, "comment": t.comment, "columns": len(t.columns)} for t in catalog.tables.values()]

    async def describe_table(self, table: str) -> dict[str, Any]:
        t = await self._table(table)
        return {
            "table": t.name,
            "comment": t.comment,
            "columns": [
                {"name": c.name, "type": c.type, "nullable": c.nullable, "comment": c.comment, "masked": c.masked}
                for c in t.columns
            ],
            "primary_key": list(t.primary_key),
            "foreign_keys": [
                {"column": fk.column, "references": f"{fk.ref_table}.{fk.ref_column}"} for fk in t.foreign_keys
            ],
        }

    async def schema_summary(self) -> str:
        """The whole visible schema as markdown. Stable output, so it caches well in prompts."""
        catalog = await self.catalog()
        lines = [
            "# Database schema",
            "",
            "PostgreSQL. Only the tables and columns below exist for queries. "
            f"Columns marked [masked] are personal data and come back as '{self.policy.pii_mask}'.",
        ]
        for t in catalog.tables.values():
            lines += ["", f"## {t.name}" + (f" - {t.comment}" if t.comment else "")]
            fks = {fk.column: f"{fk.ref_table}.{fk.ref_column}" for fk in t.foreign_keys}
            for c in t.columns:
                notes = []
                if c.name in t.primary_key:
                    notes.append("primary key")
                if c.name in fks:
                    notes.append(f"-> {fks[c.name]}")
                if c.masked:
                    notes.append("[masked]")
                extra = f" ({', '.join(notes)})" if notes else ""
                comment = f": {c.comment}" if c.comment else ""
                lines.append(f"- {c.name} {c.type}{extra}{comment}")
        return "\n".join(lines) + "\n"

    # --- queries -----------------------------------------------------------------

    async def validate(self, sql: str) -> SafeQuery:
        return validate(sql, await self.catalog(), self.policy, dialect=self.dialect)

    async def run_query(self, sql: str, source: Source = "mcp") -> QueryResult:
        started = time.perf_counter()
        try:
            safe = await self.validate(sql)
        except QueryBlocked as e:
            logger.info("query blocked source=%s code=%s", source, e.code)
            await self._log(source, sql, None, "blocked", e.message, None, None)
            raise

        try:
            result = await self._execute(safe)
        except ToolError as e:
            duration = int((time.perf_counter() - started) * 1000)
            logger.info("query failed source=%s code=%s ms=%d", source, e.code, duration)
            await self._log(
                source, sql, safe.sql, "timeout" if e.code == "timeout" else "error", e.message, duration, None
            )
            raise

        result.duration_ms = int((time.perf_counter() - started) * 1000)
        logger.info(
            "query ok source=%s rows=%d ms=%d truncated=%s",
            source,
            result.row_count,
            result.duration_ms,
            result.truncated,
        )
        await self._log(source, sql, safe.sql, "ok", None, result.duration_ms, result.row_count)
        return result

    async def sample_rows(self, table: str, n: int = MAX_SAMPLE_ROWS, source: Source = "mcp") -> QueryResult:
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= MAX_SAMPLE_ROWS:
            raise ToolError("invalid_argument", f"n must be between 1 and {MAX_SAMPLE_ROWS}.")
        t = await self._table(table)
        # The table name comes from the catalog, never from the caller's text.
        return await self.run_query(f"SELECT * FROM {t.name} LIMIT {n}", source=source)

    async def explain_query(self, sql: str, source: Source = "mcp") -> ExplainResult:
        try:
            safe = await self.validate(sql)
        except QueryBlocked as e:
            await self._log(source, sql, None, "blocked", e.message, None, None)
            raise
        prefix = "EXPLAIN QUERY PLAN " if self.dialect == "sqlite" else "EXPLAIN "
        async with self.engine.connect() as conn:
            await self._prepare(conn)
            try:
                rows = (await conn.exec_driver_sql(prefix + safe.sql)).fetchall()
            except DBAPIError as e:
                raise ToolError("query_error", _db_error_message(e)) from e
            finally:
                await conn.rollback()
        if self.dialect == "sqlite":
            plan = "\n".join(str(r[-1]) for r in rows)
            cost = None
        else:
            plan = "\n".join(str(r[0]) for r in rows)
            match = re.search(r"cost=[\d.]+\.\.([\d.]+)", plan)
            cost = float(match.group(1)) if match else None
        return ExplainResult(sql=safe.sql, plan=plan, total_cost=cost)

    async def _prepare(self, conn: AsyncConnection) -> None:
        if self.dialect == "postgres":
            # The role already defaults to these; set them per transaction anyway.
            await conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            await conn.exec_driver_sql(f"SET LOCAL statement_timeout = {int(self.policy.limits.statement_timeout_ms)}")

    async def _execute(self, safe: SafeQuery) -> QueryResult:
        limits = self.policy.limits
        # Postgres enforces the timeout itself; this is a backstop for other databases.
        deadline = limits.statement_timeout_ms / 1000 + 2
        async with self.engine.connect() as conn:
            try:
                await self._prepare(conn)
                cursor = await asyncio.wait_for(conn.exec_driver_sql(safe.sql), timeout=deadline)
                columns = list(cursor.keys())
                raw_rows = cursor.fetchmany(safe.limit)
            except TimeoutError as e:
                raise ToolError("timeout", f"The query took longer than {deadline:.0f}s and was stopped.") from e
            except DBAPIError as e:
                if _is_timeout(e):
                    raise ToolError(
                        "timeout",
                        f"The query took longer than {limits.statement_timeout_ms / 1000:g}s and was stopped. "
                        "Try narrowing it with filters or aggregation.",
                    ) from e
                raise ToolError("query_error", _db_error_message(e)) from e
            finally:
                await conn.rollback()

        rows: list[list[Cell]] = []
        size = 0
        truncated = False
        for raw in raw_rows:
            row = [_json_value(v) for v in raw]
            size += len(json.dumps(row, default=str))
            if size > limits.max_result_bytes:
                truncated = True
                break
            rows.append(row)
        return QueryResult(
            columns=columns,
            rows=rows,
            row_count=len(rows),
            truncated=truncated,
            limit=safe.limit,
            sql=safe.sql,
            masked_columns=list(safe.masked_columns),
            duration_ms=0,
        )

    async def _log(
        self,
        source: str,
        sql_text: str,
        executed_sql: str | None,
        status: str,
        reason: str | None,
        duration_ms: int | None,
        row_count: int | None,
    ) -> None:
        if self.log_engine is None:
            return
        try:
            async with self.log_engine.begin() as conn:
                await conn.execute(
                    insert(QueryLog).values(
                        source=source,
                        sql_text=sql_text[:20_000],
                        executed_sql=executed_sql,
                        status=status,
                        reason=reason,
                        duration_ms=duration_ms,
                        row_count=row_count,
                    )
                )
        except Exception:
            # Losing a log line must never fail the user's query.
            logger.exception("could not write query_log")


@lru_cache
def get_tools() -> DatabaseTools:
    from askyourdb.config import get_settings
    from askyourdb.db import app_engine, reader_engine
    from askyourdb.policy import load_policy

    return DatabaseTools(reader_engine(), load_policy(get_settings().policy_file), app_engine())
