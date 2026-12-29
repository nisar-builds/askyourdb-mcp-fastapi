"""What the agent needs from an LLM provider, independent of any SDK.

A provider starts a conversation with a system prompt, tools and a question.
Each call to `Conversation.send` returns one model turn: some text, tool calls
or both. The agent runs the tools and sends the results back on the next call.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

Mode = Literal["normal", "hard"]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    # Set when the provider sent arguments that weren't valid JSON.
    parse_error: str | None = None


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    content: str
    is_error: bool = False


@dataclass
class Usage:
    """Token counts. input_tokens excludes cached tokens on every provider."""

    input_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            self.input_tokens + other.input_tokens,
            self.cache_write_tokens + other.cache_write_tokens,
            self.cache_read_tokens + other.cache_read_tokens,
            self.output_tokens + other.output_tokens,
        )


@dataclass
class Turn:
    text: str
    tool_calls: list[ToolCall]
    usage: Usage
    # The model that produced this turn, as the provider reports it (can differ
    # from the requested one after a refusal fallback).
    model: str
    stop: Literal["tool_use", "end"] = "end"
    raw_stop_reason: str | None = None


@dataclass
class LLMError(Exception):
    """A provider call that failed after the SDK's own retries."""

    code: Literal["not_configured", "rate_limited", "unavailable", "bad_request", "refused", "incomplete"]
    message: str
    provider: str = ""
    status: int | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"


class Conversation(ABC):
    provider: str
    model: str

    @abstractmethod
    async def send(self, results: list[ToolResult] | None = None, note: str | None = None) -> Turn:
        """Get the next model turn.

        The first call sends the question. Later calls send the results of the
        previous turn's tool calls, one per call, plus an optional note for the model.
        """


class Provider(ABC):
    name: str

    @abstractmethod
    def model_for(self, mode: Mode) -> str: ...

    @abstractmethod
    def start(self, system: str, tools: list[ToolSpec], question: str, mode: Mode = "normal") -> Conversation: ...
