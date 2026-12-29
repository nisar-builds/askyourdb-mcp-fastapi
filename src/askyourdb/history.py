"""Saving and reading /ask results in ask_history (owner role)."""

import logging
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from askyourdb.llm.agent import AgentResult
from askyourdb.models import AskHistory

logger = logging.getLogger("askyourdb.history")


class HistoryItem(BaseModel):
    id: int
    created_at: datetime
    question: str
    provider: str
    model: str
    mode: str
    status: str
    row_count: int
    cost_usd: float | None
    duration_ms: int


class HistoryEntry(AgentResult):
    id: int
    created_at: datetime


# Saved as columns of their own; everything else of the result goes into the JSON column.
COLUMN_FIELDS = {"question", "provider", "model", "mode", "status", "answer", "sql", "row_count", "duration_ms"}


async def save(engine: AsyncEngine, result: AgentResult) -> int | None:
    """Store a result and return its id. A failed write is logged, never raised."""
    usage = result.usage
    try:
        async with engine.begin() as conn:
            row = await conn.execute(
                insert(AskHistory)
                .values(
                    **result.model_dump(include=COLUMN_FIELDS),
                    result=result.model_dump(mode="json", exclude=COLUMN_FIELDS | {"usage", "cost_usd"}),
                    input_tokens=usage.input_tokens,
                    cache_write_tokens=usage.cache_write_tokens,
                    cache_read_tokens=usage.cache_read_tokens,
                    output_tokens=usage.output_tokens,
                    cost_usd=None if result.cost_usd is None else Decimal(str(result.cost_usd)),
                )
                .returning(AskHistory.id)
            )
            return row.scalar_one()
    except Exception:
        logger.exception("could not save ask_history")
        return None


def _cost(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


async def recent(engine: AsyncEngine, limit: int = 50) -> list[HistoryItem]:
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                select(AskHistory.__table__).order_by(AskHistory.created_at.desc(), AskHistory.id.desc()).limit(limit)
            )
        ).all()
    return [
        HistoryItem(
            id=r.id,
            created_at=r.created_at,
            question=r.question,
            provider=r.provider,
            model=r.model,
            mode=r.mode,
            status=r.status,
            row_count=r.row_count,
            cost_usd=_cost(r.cost_usd),
            duration_ms=r.duration_ms,
        )
        for r in rows
    ]


async def get(engine: AsyncEngine, history_id: int) -> HistoryEntry | None:
    async with engine.connect() as conn:
        r = (await conn.execute(select(AskHistory.__table__).where(AskHistory.id == history_id))).one_or_none()
    if r is None:
        return None
    return HistoryEntry(
        id=r.id,
        created_at=r.created_at,
        question=r.question,
        provider=r.provider,
        model=r.model,
        mode=r.mode,
        status=r.status,
        answer=r.answer,
        sql=r.sql,
        row_count=r.row_count,
        duration_ms=r.duration_ms,
        usage={
            "input_tokens": r.input_tokens,
            "cache_write_tokens": r.cache_write_tokens,
            "cache_read_tokens": r.cache_read_tokens,
            "output_tokens": r.output_tokens,
        },
        cost_usd=_cost(r.cost_usd),
        **r.result,
    )
