import hmac
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy import text
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from askyourdb import __version__
from askyourdb.api import ask, history
from askyourdb.config import Settings, get_settings
from askyourdb.db import app_engine, reader_engine
from askyourdb.mcp_server import server as mcp_server

logger = logging.getLogger("askyourdb")


class RequireBearerToken:
    """Small ASGI guard for /mcp. FastAPI dependencies don't apply to raw ASGI routes."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        self.app = app
        self.expected = f"Bearer {token}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            given = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(given, self.expected):
                response = JSONResponse(
                    {"error": "unauthorized", "message": "Send Authorization: Bearer <MCP_TOKEN>."},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def mcp_route(server: MCPServer, settings: Settings) -> Route:
    """The MCP endpoint as a plain route at /mcp (a Mount would redirect /mcp to /mcp/)."""
    hosts = settings.allowed_hosts()
    security = None
    if hosts:
        security = TransportSecuritySettings(
            allowed_hosts=hosts,
            allowed_origins=[f"{scheme}://{h}" for h in hosts for scheme in ("http", "https")],
        )
    sdk_app = server.streamable_http_app(streamable_http_path="/mcp", stateless_http=True, transport_security=security)
    endpoint: ASGIApp = sdk_app.routes[0].endpoint
    if settings.mcp_token:
        endpoint = RequireBearerToken(endpoint, settings.mcp_token)
    return Route("/mcp", endpoint=endpoint)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    logging.basicConfig(level=get_settings().log_level, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # The MCP session manager has to run inside the host app's lifespan when mounted.
    async with mcp_server.session_manager.run():
        yield
    await reader_engine().dispose()
    await app_engine().dispose()


app = FastAPI(title="AskYourDB", version=__version__, lifespan=lifespan)
app.include_router(ask.router)
app.include_router(history.router)
app.router.routes.append(mcp_route(mcp_server, get_settings()))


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


def mount_web(app: FastAPI, dist: Path) -> bool:
    """Serve the built React app at /. API routes are matched first because they were added earlier."""
    if not (dist / "index.html").is_file():
        logger.info("no web build at %s; run `npm run build` in web/ to serve the UI", dist)
        return False
    app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    return True


mount_web(app, Path(get_settings().web_dist))


def run() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run("askyourdb.main:app", host=settings.host, port=settings.port, reload=False)
