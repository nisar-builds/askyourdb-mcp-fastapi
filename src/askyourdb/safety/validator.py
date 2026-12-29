"""SQL safety checks.

Every query from a model or an MCP client goes through validate() before it
reaches the database. The checks run on sqlglot's parse tree, not on the text,
so comments, odd spacing and nesting can't hide anything. In order:

 1. not empty, not too long, parses as PostgreSQL
 2. exactly one statement, and it is a SELECT (or UNION etc. of SELECTs)
 3. nothing that writes or locks anywhere in the tree, including inside CTEs
 4. no dangerous or system functions (pg_sleep, set_config, dblink, ...)
 5. only allowed tables; no pg_catalog or information_schema
 6. only allowed columns (SELECT * expands to the allowed ones)
 7. no whole-row references like row_to_json(c), which would bypass column rules
 8. PII columns replaced with a masked value wherever they appear
 9. LIMIT added or lowered to the policy maximum

The database role is read-only as well; this is the first line, not the only one.
"""

import logging
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import OptimizeError, ParseError, SqlglotError, TokenError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, traverse_scope

from askyourdb.catalog import Catalog
from askyourdb.errors import ToolError
from askyourdb.policy import Policy

# sqlglot warns when it falls back to a generic Command; we block those anyway.
logging.getLogger("sqlglot").setLevel(logging.ERROR)

READ_DIALECT = "postgres"

WRITE_NODES = tuple(
    getattr(exp, name)
    for name in (
        "Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "TruncateTable", "Copy",
        "Command", "Set", "Transaction", "Commit", "Rollback", "Grant", "Revoke", "Use", "Pragma",
        "Kill", "LoadData", "Cache", "Uncache", "Refresh", "Analyze", "Describe", "Show",
    )
    if hasattr(exp, name)
)  # fmt: skip

BLOCKED_FUNCTIONS = {
    "set_config", "current_setting", "nextval", "setval", "currval", "lastval",
    "query_to_xml", "query_to_xmlschema", "query_to_xml_and_xmlschema", "cursor_to_xml",
    "table_to_xml", "schema_to_xml", "database_to_xml",
    "inet_server_addr", "inet_server_port", "inet_client_addr", "version", "current_version",
}  # fmt: skip
BLOCKED_PREFIXES = ("pg_", "dblink", "lo_", "txid_", "xid")
# sqlglot's own names for these in the Postgres dialect are listed too.
TABLE_FUNCTIONS = {"generate_series", "exploding_generate_series", "unnest", "explode"}
SYSTEM_SCHEMAS = {"pg_catalog", "information_schema", "pg_toast"}


class QueryBlocked(ToolError):
    """The query was refused by a safety rule. `code` says which one."""


@dataclass(frozen=True)
class SafeQuery:
    original_sql: str
    sql: str
    tables: tuple[str, ...]
    masked_columns: tuple[str, ...]
    limit: int


def validate(sql: str, catalog: Catalog, policy: Policy, dialect: str = READ_DIALECT) -> SafeQuery:
    """Check a query and return the version that is safe to run, or raise QueryBlocked."""
    text = (sql or "").strip()
    if not text:
        raise QueryBlocked("empty_query", "The query is empty.")
    if len(text) > policy.limits.max_sql_length:
        raise QueryBlocked("query_too_long", f"The query is longer than {policy.limits.max_sql_length} characters.")

    root = _parse_single(text)
    _check_statement_kind(root)
    _check_nodes(root)
    _check_functions(root)
    root = normalize_identifiers(root, dialect=READ_DIALECT)
    tables = _check_tables(root, catalog)
    root = _qualify(root, catalog)
    _check_whole_row_refs(root)
    masked = _mask_pii(root, policy)
    limit = _enforce_limit(root, policy)

    try:
        out = root.sql(dialect=dialect, pretty=True, comments=False)
    except SqlglotError as e:
        raise QueryBlocked("invalid_query", f"Could not prepare the query: {e}") from e
    return SafeQuery(text, out, tuple(sorted(tables)), tuple(sorted(masked)), limit)


def _parse_single(text: str) -> exp.Expression:
    try:
        statements = [s for s in sqlglot.parse(text, read=READ_DIALECT) if s is not None]
    except (ParseError, TokenError) as e:
        first = str(e).splitlines()[0] if str(e) else "syntax error"
        raise QueryBlocked("parse_error", f"Could not parse the SQL: {first}") from e
    if not statements:
        raise QueryBlocked("empty_query", "The query is empty.")
    if len(statements) > 1:
        raise QueryBlocked("multiple_statements", "Only one statement is allowed per query.")
    return statements[0]


def _statement_name(node: exp.Expression) -> str:
    if isinstance(node, exp.Command):
        return str(node.this).upper()
    return node.key.upper()


def _check_statement_kind(root: exp.Expression) -> None:
    if not isinstance(root, exp.Select | exp.SetOperation):
        raise QueryBlocked(
            "not_a_select", f"Only SELECT queries are allowed; this is a {_statement_name(root)} statement."
        )


def _check_nodes(root: exp.Expression) -> None:
    for node in root.walk():
        if isinstance(node, WRITE_NODES):
            raise QueryBlocked(
                "write_not_allowed", f"{_statement_name(node)} is not allowed; queries can only read data."
            )
        if isinstance(node, exp.Lock):
            raise QueryBlocked("locking_not_allowed", "Locking clauses such as FOR UPDATE are not allowed.")
        if isinstance(node, exp.Into):
            raise QueryBlocked("select_into_not_allowed", "SELECT ... INTO creates a table and is not allowed.")
        if isinstance(node, exp.Select) and node.args.get("into"):
            raise QueryBlocked("select_into_not_allowed", "SELECT ... INTO creates a table and is not allowed.")


def _function_name(node: exp.Func) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.name).lower()
    return node.sql_name().lower()


def _check_functions(root: exp.Expression) -> None:
    for node in root.find_all(exp.Func):
        name = _function_name(node)
        if name in BLOCKED_FUNCTIONS or name.startswith(BLOCKED_PREFIXES):
            raise QueryBlocked("function_not_allowed", f"The function {name}() is not allowed.")
    if hasattr(exp, "NextValueFor") and root.find(exp.NextValueFor):
        raise QueryBlocked("function_not_allowed", "Sequence functions are not allowed.")


def _check_tables(root: exp.Expression, catalog: Catalog) -> set[str]:
    cte_names = {cte.alias_or_name for cte in root.find_all(exp.CTE)}
    used: set[str] = set()
    for table in root.find_all(exp.Table):
        if isinstance(table.this, exp.Func):  # FROM generate_series(...) and friends
            name = _function_name(table.this)
            if name not in TABLE_FUNCTIONS:
                raise QueryBlocked("function_not_allowed", f"The table function {name}() is not allowed.")
            continue
        name, schema = table.name, table.db
        if table.catalog:
            raise QueryBlocked("table_not_allowed", f"Cross-database references are not allowed ({table.sql()}).")
        if schema in SYSTEM_SCHEMAS or schema.startswith("pg_") or name.startswith("pg_"):
            raise QueryBlocked("system_catalog_not_allowed", "System catalogs are not available to queries.")
        if not schema and name in cte_names:
            continue
        if schema and schema != "public":
            raise QueryBlocked("table_not_allowed", f"Schema {schema!r} is not available.")
        # Exact match: unquoted names are already lowercased, quoted ones are case-sensitive.
        if name not in catalog.tables:
            available = ", ".join(sorted(catalog.tables))
            raise QueryBlocked("table_not_allowed", f"Table {name!r} is not available. Available tables: {available}.")
        used.add(name)
    return used


def _qualify(root: exp.Expression, catalog: Catalog) -> exp.Expression:
    # Qualify against the allowed columns only: unknown or hidden columns fail
    # here, and SELECT * expands to the allowed columns.
    try:
        return qualify(
            root,
            dialect=READ_DIALECT,
            schema=catalog.sqlglot_schema(),
            quote_identifiers=False,
            identify=False,
        )
    except OptimizeError as e:
        message = str(e).split(". Line:")[0]
        if "could not be resolved" in message:
            raise QueryBlocked(
                "column_not_allowed", f"{message}. Use describe_table to see the available columns."
            ) from e
        raise QueryBlocked("invalid_query", message) from e
    except SqlglotError as e:
        raise QueryBlocked("invalid_query", str(e).splitlines()[0]) from e


def _check_whole_row_refs(root: exp.Expression) -> None:
    source_names: set[str] = set()
    for scope in traverse_scope(root):
        source_names.update(scope.sources)
    for col in root.find_all(exp.Column, exp.TableColumn):
        if (
            isinstance(col, exp.TableColumn)
            or isinstance(col.this, exp.Star)
            or (not col.table and col.name in source_names)
        ):
            raise QueryBlocked(
                "whole_row_not_allowed",
                "Whole-row references like row_to_json(t) or t.* inside a function are not allowed; "
                "name the columns you need.",
            )
    for star in root.find_all(exp.Star):
        if not isinstance(star.parent, exp.Count | exp.Column):
            raise QueryBlocked("whole_row_not_allowed", "* is only allowed in SELECT * and COUNT(*).")


def _source_table(scope: Scope, column: exp.Column) -> exp.Table | None:
    current: Scope | None = scope
    while current is not None:
        source = current.sources.get(column.table)
        if source is not None:
            return source if isinstance(source, exp.Table) else None
        current = current.parent
    return None


def _mask_pii(root: exp.Expression, policy: Policy) -> set[str]:
    masked: set[str] = set()
    if policy.allow_pii:
        return masked
    for scope in traverse_scope(root):
        for col in list(scope.columns):
            table = _source_table(scope, col)
            if table is not None and policy.is_masked(table.name, col.name):
                masked.add(f"{table.name}.{col.name}")
                # A cast, not a bare literal: Postgres rejects constants in GROUP BY / ORDER BY.
                col.replace(exp.cast(exp.Literal.string(policy.pii_mask), "text"))
    return masked


def _limit_value(node: exp.Expression | None) -> int | None:
    if node is None:
        return None
    value = node.args.get("count") if isinstance(node, exp.Fetch) else node.expression
    if isinstance(value, exp.Literal) and value.is_int:
        return int(value.this)
    return None


def _enforce_limit(root: exp.Expression, policy: Policy) -> int:
    existing = root.args.get("limit")
    requested = _limit_value(existing)
    limit = policy.limits.default_limit if requested is None else min(requested, policy.limits.max_limit)
    root.set("limit", exp.Limit(expression=exp.Literal.number(limit)))
    return limit
