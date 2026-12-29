"""What the tools can see of the database: allowed tables and columns only.

The catalog is reflected from the live database (so it works on any client
database) and then filtered through the policy. Nothing outside it is ever
shown to a caller or accepted in a query.
"""

from dataclasses import dataclass

from sqlalchemy import MetaData, inspect
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from askyourdb.policy import Policy


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    nullable: bool
    comment: str | None
    masked: bool


@dataclass(frozen=True)
class ForeignKey:
    column: str
    ref_table: str
    ref_column: str


@dataclass(frozen=True)
class Table:
    name: str
    comment: str | None
    columns: tuple[Column, ...]
    primary_key: tuple[str, ...]
    foreign_keys: tuple[ForeignKey, ...]

    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]


@dataclass(frozen=True)
class Catalog:
    tables: dict[str, Table]

    def get(self, name: str) -> Table | None:
        return self.tables.get(name.lower())

    def sqlglot_schema(self) -> dict[str, dict[str, str]]:
        """Allowed columns per table, in the shape sqlglot's qualifier wants."""
        return {t.name: {c.name: c.type for c in t.columns} for t in self.tables.values()}


def _build(raw: dict[str, dict], policy: Policy) -> Catalog:
    tables: dict[str, Table] = {}
    for name in sorted(raw):
        info = raw[name]
        allowed = set(policy.allowed_columns(name, [c["name"] for c in info["columns"]]))
        columns = tuple(
            Column(
                name=c["name"],
                type=c["type"],
                nullable=c["nullable"],
                comment=c.get("comment"),
                masked=policy.is_masked(name, c["name"]),
            )
            for c in info["columns"]
            if c["name"] in allowed
        )
        tables[name] = Table(
            name=name,
            comment=info.get("comment"),
            columns=columns,
            primary_key=tuple(c for c in info["primary_key"] if c in allowed),
            foreign_keys=(),
        )
    # Only keep foreign keys whose both ends are visible.
    for name, info in raw.items():
        fks = tuple(
            ForeignKey(fk["column"], fk["ref_table"], fk["ref_column"])
            for fk in info["foreign_keys"]
            if fk["column"] in tables[name].column_names()
            and fk["ref_table"] in tables
            and fk["ref_column"] in tables[fk["ref_table"]].column_names()
        )
        t = tables[name]
        tables[name] = Table(t.name, t.comment, t.columns, t.primary_key, fks)
    return Catalog(tables)


def _reflect_sync(conn: Connection, policy: Policy) -> dict[str, dict]:
    insp = inspect(conn)
    raw: dict[str, dict] = {}
    for name in insp.get_table_names():
        if not policy.allows_table(name):
            continue
        try:
            comment = insp.get_table_comment(name).get("text")
        except NotImplementedError:  # SQLite has no comments
            comment = None
        raw[name] = {
            "comment": comment,
            "columns": [
                {
                    "name": c["name"],
                    "type": str(c["type"]).lower(),
                    "nullable": c["nullable"],
                    "comment": c.get("comment"),
                }
                for c in insp.get_columns(name)
            ],
            "primary_key": insp.get_pk_constraint(name).get("constrained_columns") or [],
            "foreign_keys": [
                {"column": col, "ref_table": fk["referred_table"], "ref_column": ref}
                for fk in insp.get_foreign_keys(name)
                for col, ref in zip(fk["constrained_columns"], fk["referred_columns"], strict=True)
            ],
        }
    return raw


async def reflect_catalog(engine: AsyncEngine, policy: Policy) -> Catalog:
    async with engine.connect() as conn:
        raw = await conn.run_sync(_reflect_sync, policy)
    return _build(raw, policy)


def catalog_from_metadata(metadata: MetaData, policy: Policy) -> Catalog:
    """Build a catalog from SQLAlchemy models, without a database. Used in tests."""
    raw: dict[str, dict] = {}
    for table in metadata.sorted_tables:
        if not policy.allows_table(table.name):
            continue
        raw[table.name] = {
            "comment": table.comment,
            "columns": [
                {"name": c.name, "type": str(c.type).lower(), "nullable": c.nullable, "comment": c.comment}
                for c in table.columns
            ],
            "primary_key": [c.name for c in table.primary_key.columns],
            "foreign_keys": [
                {"column": fk.parent.name, "ref_table": fk.column.table.name, "ref_column": fk.column.name}
                for fk in table.foreign_keys
            ],
        }
    return _build(raw, policy)
