import logging
import tomllib
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field

from askyourdb.llm.base import Usage

logger = logging.getLogger("askyourdb.llm")

PER_MILLION = 1_000_000


class Price(BaseModel):
    """USD per million tokens."""

    input: float = Field(ge=0)
    cache_write: float = Field(ge=0)
    cache_read: float = Field(ge=0)
    output: float = Field(ge=0)


class PriceTable(BaseModel):
    models: dict[str, Price] = {}

    def for_model(self, model: str) -> Price | None:
        if model in self.models:
            return self.models[model]
        # Providers sometimes answer with a dated or suffixed name, e.g. "gpt-6-luna-2026-11-04".
        matches = [name for name in self.models if model.startswith(name)]
        return self.models[max(matches, key=len)] if matches else None

    def cost(self, model: str, usage: Usage) -> float | None:
        price = self.for_model(model)
        if price is None:
            logger.warning("no price for model %s; cost not tracked", model)
            return None
        total = (
            usage.input_tokens * price.input
            + usage.cache_write_tokens * price.cache_write
            + usage.cache_read_tokens * price.cache_read
            + usage.output_tokens * price.output
        )
        return total / PER_MILLION


def load_prices(path: str | Path) -> PriceTable:
    path = Path(path)
    if not path.exists():
        logger.warning("price file %s not found; costs not tracked", path)
        return PriceTable()
    with path.open("rb") as f:
        return PriceTable.model_validate(tomllib.load(f))


@lru_cache
def get_prices() -> PriceTable:
    from askyourdb.config import get_settings

    return load_prices(get_settings().prices_file)
