"""Claude through the Anthropic Messages API.

- The system prompt (instructions plus the schema summary) and the tool list are
  the same for every question, so they are cached: one breakpoint on the system
  block covers tools and system, and the top-level cache_control caches the
  growing conversation between turns of the same question.
- The conversation is append-only: every assistant turn goes back exactly as it
  came, thinking blocks included.
- Retries on 429, 5xx and timeouts are left to the SDK (max_retries).
"""

import logging
from typing import Any

import anthropic
from anthropic import AsyncAnthropic

from askyourdb.llm.base import Conversation, LLMError, Mode, Provider, ToolCall, ToolResult, ToolSpec, Turn, Usage

logger = logging.getLogger("askyourdb.llm")

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Blocks the model writes for itself. Before the last "fallback" block they belong
# to the model that declined and must not be sent back.
MODEL_INTERNAL_BLOCKS = {"thinking", "redacted_thinking", "tool_use"}


def _usage(usage: Any) -> Usage:
    return Usage(
        input_tokens=usage.input_tokens or 0,
        cache_write_tokens=getattr(usage, "cache_creation_input_tokens", None) or 0,
        cache_read_tokens=getattr(usage, "cache_read_input_tokens", None) or 0,
        output_tokens=usage.output_tokens or 0,
    )


def _content_to_echo(content: list[Any]) -> list[Any]:
    """The assistant content to append to the conversation.

    Normally all of it. After a fallback, model-internal blocks that come before the
    last fallback block were written by the model that declined, so they are left out;
    the fallback block itself stays where it was.
    """
    last_fallback = max((i for i, b in enumerate(content) if b.type == "fallback"), default=None)
    if last_fallback is None:
        return list(content)
    return [b for i, b in enumerate(content) if i >= last_fallback or b.type not in MODEL_INTERNAL_BLOCKS]


def _error(exc: Exception) -> LLMError:
    status = getattr(exc, "status_code", None)
    if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError | anthropic.CredentialsError):
        return LLMError(
            "not_configured",
            "Anthropic rejected the credentials. Run `ant auth login` or set ANTHROPIC_API_KEY in .env.",
            "anthropic",
            status,
        )
    if isinstance(exc, anthropic.RateLimitError):
        return LLMError("rate_limited", "Anthropic rate limit reached; try again in a minute.", "anthropic", status)
    if isinstance(exc, anthropic.APITimeoutError):
        return LLMError("unavailable", "Anthropic did not answer in time.", "anthropic", status)
    if isinstance(exc, anthropic.APIConnectionError):
        return LLMError("unavailable", "Could not reach the Anthropic API.", "anthropic", status)
    if isinstance(exc, anthropic.APIStatusError):
        if status is not None and status >= 500:
            return LLMError("unavailable", f"Anthropic API error ({status}); try again shortly.", "anthropic", status)
        return LLMError("bad_request", f"Anthropic rejected the request ({status}): {exc.message}", "anthropic", status)
    return LLMError("unavailable", f"Anthropic call failed: {exc}", "anthropic", status)


class AnthropicConversation(Conversation):
    provider = "anthropic"

    def __init__(
        self,
        client: AsyncAnthropic,
        model: str,
        effort: str,
        system: str,
        tools: list[ToolSpec],
        question: str,
        max_tokens: int,
        fallback: bool,
    ) -> None:
        self.client = client
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.fallback = fallback
        self.system = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        self.tools = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]
        self.messages: list[dict[str, Any]] = []
        self._question = question
        self._schema_retry_used = False

    async def send(self, results: list[ToolResult] | None = None, note: str | None = None) -> Turn:
        if not self.messages:
            self.messages.append({"role": "user", "content": self._question})
        else:
            content: list[dict[str, Any]] = [
                {"type": "tool_result", "tool_use_id": r.call_id, "content": r.content, "is_error": r.is_error}
                for r in results or []
            ]
            if note:
                content.append({"type": "text", "text": note})
            self.messages.append({"role": "user", "content": content})

        response = await self._create()
        if response.stop_reason == "schema_enforcement_failed" and not self._schema_retry_used:
            # The tool input didn't match its schema. Discard the turn and ask again, once.
            self._schema_retry_used = True
            logger.info("schema_enforcement_failed from %s, resending once", response.model)
            response = await self._create()

        usage = _usage(response.usage)
        stop = response.stop_reason
        if stop == "refusal":
            category = getattr(getattr(response, "stop_details", None), "category", None)
            raise LLMError(
                "refused", "The model declined to answer this question.", "anthropic", details={"category": category}
            )
        if stop == "max_tokens":
            raise LLMError("incomplete", "The model ran out of output tokens before finishing.", "anthropic")
        if stop not in ("tool_use", "end_turn", "stop_sequence"):
            raise LLMError("incomplete", f"The model stopped early ({stop}).", "anthropic")

        self.messages.append({"role": "assistant", "content": _content_to_echo(response.content)})
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        calls = (
            [ToolCall(b.id, b.name, dict(b.input or {})) for b in response.content if b.type == "tool_use"]
            if stop == "tool_use"
            else []
        )
        return Turn(
            text=text,
            tool_calls=calls,
            usage=usage,
            model=response.model,
            stop="tool_use" if calls else "end",
            raw_stop_reason=stop,
        )

    async def _create(self) -> Any:
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": self.system,
            "tools": self.tools,
            "tool_choice": {"type": "auto"},
            "messages": self.messages,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": self.effort},
            "cache_control": {"type": "ephemeral"},
        }
        try:
            if self.fallback:
                return await self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **params)
            return await self.client.messages.create(**params)
        except anthropic.APIError as e:
            raise _error(e) from e
        except anthropic.AnthropicError as e:
            raise _error(e) from e
        except TypeError as e:
            # The SDK raises TypeError before sending anything when it finds no credentials at all.
            if "authentication" not in str(e).lower():
                raise
            raise LLMError(
                "not_configured",
                "No Anthropic credentials found. Run `ant auth login` or set ANTHROPIC_API_KEY in .env.",
                "anthropic",
            ) from e


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(
        self,
        api_key: str | None,
        model: str,
        hard_model: str,
        effort: str = "medium",
        hard_effort: str = "high",
        refusal_fallback: bool = True,
        max_retries: int = 3,
        timeout: float = 120,
        max_tokens: int = 16000,
        client: AsyncAnthropic | None = None,
    ) -> None:
        # With no key the SDK looks for other credentials, such as an `ant auth login` profile.
        if client is None:
            try:
                client = AsyncAnthropic(api_key=api_key, max_retries=max_retries, timeout=timeout)
            except anthropic.AnthropicError as e:
                # e.g. ANTHROPIC_PROFILE names a profile that doesn't exist
                raise LLMError("not_configured", f"Anthropic credentials could not be loaded: {e}", "anthropic") from e
        self.client = client
        self.models = {"normal": model, "hard": hard_model}
        self.efforts = {"normal": effort, "hard": hard_effort}
        self.refusal_fallback = refusal_fallback
        self.max_tokens = max_tokens

    def model_for(self, mode: Mode) -> str:
        return self.models[mode]

    def start(self, system: str, tools: list[ToolSpec], question: str, mode: Mode = "normal") -> Conversation:
        model = self.models[mode]
        return AnthropicConversation(
            self.client,
            model=model,
            effort=self.efforts[mode],
            system=system,
            tools=tools,
            question=question,
            max_tokens=self.max_tokens,
            # Server-side fallbacks exist for the Sonnet and Opus models, not for Haiku.
            fallback=self.refusal_fallback and mode == "hard" and "haiku" not in model,
        )
