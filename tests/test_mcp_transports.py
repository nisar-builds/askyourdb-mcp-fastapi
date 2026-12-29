"""The MCP server over its real transports: Streamable HTTP (via uvicorn) and stdio (as a subprocess)."""

import os
import socket
import sys
import threading
import time
from collections.abc import Generator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import httpx2
import pytest
import uvicorn
from fastapi import FastAPI
from mcp import Client, StdioServerParameters

from askyourdb.config import Settings
from askyourdb.db import make_engine
from askyourdb.main import mcp_route
from askyourdb.mcp_server import create_mcp_server
from askyourdb.policy import load_policy
from askyourdb.tools import DatabaseTools
from tests.conftest import N_ORDERS

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "test-token"
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
}
HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


class Bearer(httpx2.Auth):
    def __init__(self, token: str) -> None:
        self.token = token

    def auth_flow(self, request):
        request.headers["Authorization"] = f"Bearer {self.token}"
        yield request


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def live_url(seeded_sqlite) -> Generator[str]:
    """Serve /mcp with uvicorn in a background thread, the same way main.py wires it."""
    holder: dict[str, DatabaseTools] = {}

    def tools() -> DatabaseTools:
        # Created on first use, inside the server's event loop.
        if "tools" not in holder:
            holder["tools"] = DatabaseTools(make_engine(seeded_sqlite), load_policy(ROOT / "config/policy.toml"))
        return holder["tools"]

    server = create_mcp_server(tools)

    @asynccontextmanager
    async def lifespan(_app):
        async with server.session_manager.run():
            yield
        if "tools" in holder:
            await holder["tools"].engine.dispose()

    app = FastAPI(lifespan=lifespan)
    app.router.routes.append(mcp_route(server, Settings(mcp_token=TOKEN)))
    port = free_port()
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=uv.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not uv.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("uvicorn did not start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    uv.should_exit = True
    thread.join(timeout=10)


def test_http_requires_the_token(live_url):
    response = httpx.post(live_url, json=INITIALIZE, headers=HEADERS)
    assert response.status_code == 401
    response = httpx.post(live_url, json=INITIALIZE, headers={**HEADERS, "Authorization": "Bearer wrong"})
    assert response.status_code == 401


def test_http_answers_at_mcp_without_a_redirect(live_url):
    response = httpx.post(
        live_url, json=INITIALIZE, headers={**HEADERS, "Authorization": f"Bearer {TOKEN}"}, follow_redirects=False
    )
    assert response.status_code == 200


def test_http_rejects_unknown_host_headers(live_url):
    # DNS-rebinding protection: only localhost Host headers unless MCP_ALLOWED_HOSTS says otherwise.
    response = httpx.post(
        live_url, json=INITIALIZE, headers={**HEADERS, "Authorization": f"Bearer {TOKEN}", "Host": "evil.example.com"}
    )
    assert response.status_code == 421


async def test_http_client_round_trip(live_url):
    async with Client(live_url, auth=Bearer(TOKEN)) as client:
        names = {t.name for t in (await client.list_tools()).tools}
        assert "run_query" in names
        result = await client.call_tool("run_query", {"sql": "SELECT count(*) FROM orders"})
        assert result.structured_content["rows"] == [[N_ORDERS]]


async def test_stdio_round_trip(seeded_sqlite):
    env = {**os.environ, "DATABASE_URL": seeded_sqlite, "APP_DATABASE_URL": seeded_sqlite}
    params = StdioServerParameters(command=sys.executable, args=["-m", "askyourdb.mcp_server"], cwd=str(ROOT), env=env)
    async with Client(params) as client:
        assert len((await client.list_tools()).tools) == 5
        result = await client.call_tool("run_query", {"sql": "SELECT count(*) FROM orders"})
        assert result.structured_content["rows"] == [[N_ORDERS]]
        blocked = await client.call_tool("run_query", {"sql": "DELETE FROM orders"})
        assert blocked.is_error
