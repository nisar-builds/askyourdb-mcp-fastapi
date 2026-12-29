from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncEngine

from askyourdb import history
from askyourdb.api.deps import get_history_engine
from askyourdb.history import HistoryEntry, HistoryItem

router = APIRouter(tags=["history"])


@router.get("/history")
async def list_history(
    engine: Annotated[AsyncEngine, Depends(get_history_engine)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[HistoryItem]:
    """Recent questions, newest first."""
    return await history.recent(engine, limit)


@router.get("/history/{history_id}", responses={404: {"description": "No question with this id."}})
async def get_history(history_id: int, engine: Annotated[AsyncEngine, Depends(get_history_engine)]) -> HistoryEntry:
    """One past question with its full answer, SQL, rows, chart and cost."""
    entry = await history.get(engine, history_id)
    if entry is None:
        raise HTTPException(404, detail={"code": "not_found", "message": f"No question with id {history_id}."})
    return entry
