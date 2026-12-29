import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from askyourdb import __version__
from askyourdb.config import get_settings
from askyourdb.db import app_engine, reader_engine

logger = logging.getLogger("askyourdb")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    logging.basicConfig(level=get_settings().log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    yield
    await reader_engine().dispose()
    await app_engine().dispose()


app = FastAPI(title="AskYourDB", version=__version__, lifespan=lifespan)


@app.get("/health", tags=["meta"])
async def health() -> JSONResponse:
    """Liveness plus a round trip to the database with the read-only role."""
    try:
        async with reader_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        logger.warning("health check failed: %s", exc)
        return JSONResponse({"status": "degraded", "database": "unreachable"}, status_code=503)
    return JSONResponse({"status": "ok", "database": "ok", "version": __version__})


def run() -> None:
    import uvicorn

    uvicorn.run("askyourdb.main:app", host="127.0.0.1", port=8000, reload=False)
