"""read-only role for user queries

The role name and password come from DATABASE_URL, so the app and the database
always agree. The role can SELECT the retail tables and nothing else, every
transaction it opens is read-only, and every statement is cut off after 5 seconds.

Revision ID: 0002
Revises: 0001
"""

import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op
from sqlalchemy.engine import make_url

from askyourdb.config import get_settings
from askyourdb.models import RETAIL_TABLES

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATEMENT_TIMEOUT = "5s"
ROLE_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def _reader() -> tuple[str, str]:
    url = make_url(context.config.attributes.get("reader_url") or get_settings().database_url)
    if not url.username or not ROLE_NAME.match(url.username):
        raise ValueError(f"DATABASE_URL user {url.username!r} is not a plain lowercase role name")
    if not url.password:
        raise ValueError("DATABASE_URL must include a password for the read-only role")
    return url.username, url.password


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    role, password = _reader()
    owner = op.get_bind().execute(sa.text("SELECT current_user")).scalar_one()
    if role == owner:
        raise ValueError("DATABASE_URL must use a different role than APP_DATABASE_URL")

    exists = op.get_bind().execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}).scalar()
    verb = "ALTER" if exists else "CREATE"
    op.execute(
        f"{verb} ROLE {role} LOGIN PASSWORD {_literal(password)} "
        "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 20"
    )
    op.execute(f"ALTER ROLE {role} SET default_transaction_read_only = on")
    op.execute(f"ALTER ROLE {role} SET statement_timeout = '{STATEMENT_TIMEOUT}'")
    op.execute(f"ALTER ROLE {role} SET idle_in_transaction_session_timeout = '10s'")

    op.execute(f"DO $$ BEGIN EXECUTE format('GRANT CONNECT ON DATABASE %I TO {role}', current_database()); END $$")
    op.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
    op.execute(f"GRANT SELECT ON {', '.join(RETAIL_TABLES)} TO {role}")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    role, _ = _reader()
    op.execute(f"REVOKE ALL ON {', '.join(RETAIL_TABLES)} FROM {role}")
    op.execute(f"REVOKE ALL ON SCHEMA public FROM {role}")
    op.execute(f"DO $$ BEGIN EXECUTE format('REVOKE ALL ON DATABASE %I FROM {role}', current_database()); END $$")
    op.execute(f"DROP ROLE IF EXISTS {role}")
