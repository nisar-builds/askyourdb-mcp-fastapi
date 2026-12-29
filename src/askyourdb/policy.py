import tomllib
from pathlib import Path

from pydantic import BaseModel, Field, model_validator


class Limits(BaseModel):
    default_limit: int = Field(200, ge=1)
    max_limit: int = Field(1000, ge=1)
    statement_timeout_ms: int = Field(5000, ge=100)
    max_result_bytes: int = Field(1_000_000, ge=1000)
    max_sql_length: int = Field(10_000, ge=100)

    @model_validator(mode="after")
    def _default_within_max(self) -> "Limits":
        if self.default_limit > self.max_limit:
            raise ValueError("default_limit cannot be larger than max_limit")
        return self


class Policy(BaseModel):
    """Which tables and columns may be queried, and how results are limited."""

    tables: dict[str, list[str]]
    pii_columns: list[str] = []
    allow_pii: bool = False
    pii_mask: str = "[masked]"
    limits: Limits = Limits()

    @model_validator(mode="after")
    def _normalise(self) -> "Policy":
        self.tables = {t.lower(): [c.lower() for c in cols] for t, cols in self.tables.items()}
        self.pii_columns = [c.lower() for c in self.pii_columns]
        for ref in self.pii_columns:
            if ref.count(".") != 1:
                raise ValueError(f"pii_columns entries must look like table.column, got {ref!r}")
        return self

    def allows_table(self, table: str) -> bool:
        return table.lower() in self.tables

    def allowed_columns(self, table: str, existing: list[str]) -> list[str]:
        """Filter a table's real columns down to the allowed ones, keeping table order."""
        wanted = self.tables.get(table.lower(), [])
        if "*" in wanted:
            return list(existing)
        return [c for c in existing if c.lower() in wanted]

    def is_masked(self, table: str, column: str) -> bool:
        return not self.allow_pii and f"{table}.{column}".lower() in self.pii_columns


def load_policy(path: str | Path) -> Policy:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"policy file not found: {path.resolve()} (set POLICY_FILE)")
    with path.open("rb") as f:
        return Policy.model_validate(tomllib.load(f))
