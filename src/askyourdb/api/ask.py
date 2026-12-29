import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncEngine

from askyourdb import history
from askyourdb.api.deps import ProviderFactory, get_agent, get_history_engine, get_provider_factory
from askyourdb.config import get_settings
from askyourdb.llm.agent import Agent, AgentResult
from askyourdb.llm.base import LLMError, Mode

logger = logging.getLogger("askyourdb.api")
router = APIRouter(tags=["ask"])

# HTTP status for each provider error code.
ERROR_STATUS = {"not_configured": 503, "rate_limited": 429}


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000, examples=["Top 5 cities by revenue last quarter"])
    provider: Literal["anthropic", "openai"] | None = Field(
        default=None, description="Defaults to LLM_PROVIDER from the settings."
    )
    mode: Mode = Field(default="normal", description="'hard' uses the stronger, slower and pricier model.")

    @field_validator("question")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("question is empty")
        return value


class AskResponse(AgentResult):
    id: int | None = Field(description="ask_history id; null if saving failed.")


@router.post(
    "/ask",
    responses={
        429: {"description": "The provider's rate limit was hit, even after retries."},
        502: {"description": "The provider failed or rejected the request."},
        503: {"description": "The provider isn't configured (no API key)."},
    },
)
async def ask(
    body: AskRequest,
    agent: Annotated[Agent, Depends(get_agent)],
    providers: Annotated[ProviderFactory, Depends(get_provider_factory)],
    engine: Annotated[AsyncEngine, Depends(get_history_engine)],
) -> AskResponse:
    """Answer a question in plain English or Roman Urdu with the answer, the SQL, the rows and a chart type."""
    name = body.provider or get_settings().llm_provider
    try:
        provider = providers(name)
    except LLMError as e:
        raise HTTPException(503, detail={"code": e.code, "message": e.message, "provider": name}) from e

    result = await agent.ask(body.question, provider, body.mode)
    not_configured = result.error is not None and result.error.code == "not_configured"
    # Missing credentials isn't a question that was tried, so it stays out of the history.
    history_id = None if not_configured else await history.save(engine, result)
    u = result.usage
    logger.info(
        "ask id=%s provider=%s model=%s mode=%s status=%s tools=%d in=%d cache_write=%d cache_read=%d out=%d "
        "cost_usd=%s ms=%d",
        history_id,
        result.provider,
        result.model,
        result.mode,
        result.status,
        len(result.tool_calls),
        u.input_tokens,
        u.cache_write_tokens,
        u.cache_read_tokens,
        u.output_tokens,
        "unknown" if result.cost_usd is None else f"{result.cost_usd:.6f}",
        result.duration_ms,
    )
    if result.status == "error" and result.error is not None:
        raise HTTPException(
            ERROR_STATUS.get(result.error.code, 502),
            detail={"code": result.error.code, "message": result.error.message, "provider": name, "id": history_id},
        )
    return AskResponse(id=history_id, **result.model_dump())
