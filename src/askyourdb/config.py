from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App settings, read from environment variables or a local .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Read-only role. Every query that comes from a user or a model goes through this one.
    database_url: str = Field(
        default="postgresql+asyncpg://askyourdb_reader:reader@localhost:5432/askyourdb",
    )
    # Owner role: migrations, seeding, history and the query log.
    app_database_url: str = Field(
        default="postgresql+asyncpg://askyourdb_owner:owner@localhost:5432/askyourdb",
    )

    # Allowed tables and columns, PII masking and query limits.
    policy_file: str = "config/policy.toml"

    # MCP over HTTP. If set, clients must send "Authorization: Bearer <token>".
    mcp_token: str | None = None
    # Host headers accepted at /mcp, comma separated, e.g. "askyourdb.example.com,10.0.0.5:8000".
    # Empty means localhost only (protection against DNS rebinding).
    mcp_allowed_hosts: str = ""

    def allowed_hosts(self) -> list[str]:
        return [h.strip() for h in self.mcp_allowed_hosts.split(",") if h.strip()]

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
