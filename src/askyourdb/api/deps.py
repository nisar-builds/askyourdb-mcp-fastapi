"""Dependencies for the REST API. Tests replace them with app.dependency_overrides."""

import asyncio
from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncEngine

from askyourdb.config import get_settings
from askyourdb.db import app_engine
from askyourdb.llm import make_provider
from askyourdb.llm.agent import Agent, tool_specs_from_mcp
from askyourdb.llm.base import Provider, ToolSpec
from askyourdb.llm.pricing import get_prices
from askyourdb.tools import get_tools

ProviderFactory = Callable[[str], Provider]

_specs: list[ToolSpec] | None = None
_specs_lock = asyncio.Lock()


async def _tool_specs() -> list[ToolSpec]:
    # Read once from the MCP server, so the agent and MCP clients see the same tools.
    global _specs
    if _specs is None:
        async with _specs_lock:
            if _specs is None:
                from askyourdb.mcp_server import server

                _specs = await tool_specs_from_mcp(server)
    return _specs


async def get_agent() -> Agent:
    settings = get_settings()
    return Agent(
        get_tools(),
        await _tool_specs(),
        get_prices(),
        max_tool_calls=settings.agent_max_tool_calls,
        rows_for_model=settings.agent_rows_for_model,
    )


def get_provider_factory() -> ProviderFactory:
    settings = get_settings()
    return lambda name: make_provider(name, settings)


def get_history_engine() -> AsyncEngine:
    return app_engine()
