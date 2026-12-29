"""OpenAI models through the Responses API.

- store=False: nothing is kept on OpenAI's side, so the whole conversation is sent
  each turn. Output items (reasoning items included) go back exactly as they came.
- prompt_cache_key keeps requests with the same instructions and tools on the same
  cache; OpenAI caches long prompt prefixes automatically.
- Retries on 408, 409, 429, 5xx and timeouts are left to the SDK (max_retries).
"""

import json
import logging
from typing import Any

import openai
from openai import AsyncOpenAI

from askyourdb.llm.base import Conversation, LLMError, Mode, Provider, ToolCall, ToolResult, ToolSpec, Turn, Usage

logger = logging.getLogger("askyourdb.llm")

PROMPT_CACHE_KEY = "askyourdb-agent"


def _usage(usage: Any) -> Usage:
    if usage is None:
        return Usage()
    details = getattr(usage, "input_tokens_details", None)
    cached = getattr(details, "cached_tokens", None) or 0
    written = getattr(details, "cache_write_tokens", None) or 0
    total_in = usage.input_tokens or 0
    # OpenAI counts cached tokens inside input_tokens; split them out so every
    # provider reports the same thing.
    return Usage(
        input_tokens=max(total_in - cached - written, 0),
        cache_write_tokens=written,
        cache_read_tokens=cached,
        output_tokens=usage.output_tokens or 0,
    )


def _error(exc: Exception) -> LLMError:
    status = getattr(exc, "status_code", None)
    if isinstance(exc, openai.AuthenticationError | openai.PermissionDeniedError):
        return LLMError(
            "not_configured", "OpenAI rejected the API key. Check OPENAI_API_KEY in .env.", "openai", status
        )
    if isinstance(exc, openai.RateLimitError):
        return LLMError("rate_limited", "OpenAI rate limit or quota reached; try again later.", "openai", status)
    if isinstance(exc, openai.APITimeoutError):
        return LLMError("unavailable", "OpenAI did not answer in time.", "openai", status)
    if isinstance(exc, openai.APIConnectionError):
        return LLMError("unavailable", "Could not reach the OpenAI API.", "openai", status)
    if isinstance(exc, openai.APIStatusError):
        if status is not None and status >= 500:
            return LLMError("unavailable", f"OpenAI API error ({status}); try again shortly.", "openai", status)
        return LLMError("bad_request", f"OpenAI rejected the request ({status}): {exc.message}", "openai", status)
    return LLMError("unavailable", f"OpenAI call failed: {exc}", "openai", status)


def _item_dict(item: Any) -> dict[str, Any]:
    return item.to_dict() if hasattr(item, "to_dict") else dict(item)


class OpenAIConversation(Conversation):
    provider = "openai"

    def __init__(
        self,
        client: AsyncOpenAI,
        model: str,
        effort: str,
        system: str,
        tools: list[ToolSpec],
        question: str,
        max_tokens: int,
    ) -> None:
        self.client = client
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.instructions = system
        self.tools = [
            {"type": "function", "name": t.name, "description": t.description, "parameters": t.input_schema}
            for t in tools
        ]
        self.items: list[dict[str, Any]] = []
        self._question = question

    async def send(self, results: list[ToolResult] | None = None, note: str | None = None) -> Turn:
        if not self.items:
            self.items.append({"role": "user", "content": self._question})
        else:
            for r in results or []:
                output = r.content if not r.is_error else json.dumps({"error": r.content}, ensure_ascii=False)
                self.items.append({"type": "function_call_output", "call_id": r.call_id, "output": output})
            if note:
                self.items.append({"role": "user", "content": note})

        try:
            response = await self.client.responses.create(
                model=self.model,
                instructions=self.instructions,
                input=self.items,
                tools=self.tools,
                tool_choice="auto",
                parallel_tool_calls=True,
                reasoning={"effort": self.effort},
                max_output_tokens=self.max_tokens,
                store=False,
                prompt_cache_key=PROMPT_CACHE_KEY,
            )
        except openai.OpenAIError as e:
            raise _error(e) from e

        usage = _usage(response.usage)
        if response.status == "incomplete":
            reason = getattr(response.incomplete_details, "reason", None)
            if reason == "content_filter":
                raise LLMError("refused", "The model declined to answer this question.", "openai")
            raise LLMError("incomplete", f"The model stopped before finishing ({reason}).", "openai")
        if response.status == "failed":
            message = getattr(response.error, "message", None) or "unknown error"
            raise LLMError("unavailable", f"OpenAI could not complete the response: {message}", "openai")

        self.items.extend(_item_dict(item) for item in response.output)

        calls: list[ToolCall] = []
        texts: list[str] = []
        for item in response.output:
            if item.type == "function_call":
                try:
                    args = json.loads(item.arguments or "{}")
                    if not isinstance(args, dict):
                        raise ValueError("arguments must be a JSON object")
                    calls.append(ToolCall(item.call_id, item.name, args))
                except ValueError as e:
                    calls.append(ToolCall(item.call_id, item.name, {}, parse_error=str(e)))
            elif item.type == "message":
                for part in item.content:
                    if part.type == "output_text":
                        texts.append(part.text)
                    elif part.type == "refusal":
                        raise LLMError("refused", part.refusal or "The model declined to answer.", "openai")

        return Turn(
            text="".join(texts).strip(),
            tool_calls=calls,
            usage=usage,
            model=response.model or self.model,
            stop="tool_use" if calls else "end",
            raw_stop_reason=response.status,
        )


class OpenAIProvider(Provider):
    name = "openai"

    def __init__(
        self,
        api_key: str | None,
        model: str,
        hard_model: str,
        effort: str = "medium",
        hard_effort: str = "high",
        max_retries: int = 3,
        timeout: float = 120,
        max_tokens: int = 16000,
        client: AsyncOpenAI | None = None,
    ) -> None:
        if client is None:
            if not api_key:
                raise LLMError("not_configured", "Set OPENAI_API_KEY in .env to use OpenAI.", "openai")
            client = AsyncOpenAI(api_key=api_key, max_retries=max_retries, timeout=timeout)
        self.client = client
        self.models = {"normal": model, "hard": hard_model}
        self.efforts = {"normal": effort, "hard": hard_effort}
        self.max_tokens = max_tokens

    def model_for(self, mode: Mode) -> str:
        return self.models[mode]

    def start(self, system: str, tools: list[ToolSpec], question: str, mode: Mode = "normal") -> Conversation:
        return OpenAIConversation(
            self.client,
            model=self.models[mode],
            effort=self.efforts[mode],
            system=system,
            tools=tools,
            question=question,
            max_tokens=self.max_tokens,
        )
