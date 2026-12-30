from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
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

    # Where `askyourdb` listens. The Docker image sets HOST=0.0.0.0.
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    # The built React app (npm run build in web/). Served at / when the folder exists.
    web_dist: str = "web/dist"

    # --- LLM -------------------------------------------------------------------------
    # Which provider /ask uses when the request doesn't say: "anthropic" or "openai".
    llm_provider: Literal["anthropic", "openai"] = "anthropic"
    # Read from .env here and passed to the SDK clients. Without ANTHROPIC_API_KEY the
    # Anthropic SDK falls back to a profile from `ant auth login`.
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None

    # Model names live in config, never in code. "hard" is the "hard question" toggle.
    anthropic_model: str = "claude-haiku-5-5"
    anthropic_hard_model: str = "claude-sonnet-5-6"
    openai_model: str = "gpt-6-luna"
    openai_hard_model: str = "gpt-6.2-sol"
    # Reasoning effort: low, medium, high, xhigh or max.
    anthropic_effort: str = "medium"
    anthropic_hard_effort: str = "high"
    openai_effort: str = "medium"
    openai_hard_effort: str = "high"
    # Hard mode on Anthropic re-runs a refused request on another model inside the same call.
    anthropic_refusal_fallback: bool = True

    # The SDKs retry 429, 5xx and timeouts with exponential backoff; this is how many times.
    llm_max_retries: int = Field(default=3, ge=0, le=10)
    llm_timeout_seconds: float = Field(default=120, gt=0)
    llm_max_output_tokens: int = Field(default=16000, ge=1000)
    # Database tool calls the agent may make per question (submit_answer doesn't count).
    agent_max_tool_calls: int = Field(default=6, ge=1, le=20)
    # Rows of each query result shown to the model. The user still gets the whole result.
    agent_rows_for_model: int = Field(default=50, ge=1)

    # USD per million tokens, by model.
    prices_file: str = "config/prices.toml"

    def api_key(self, provider: str) -> str | None:
        key = self.anthropic_api_key if provider == "anthropic" else self.openai_api_key
        value = key.get_secret_value().strip() if key else ""
        return value or None


@lru_cache
def get_settings() -> Settings:
    return Settings()
