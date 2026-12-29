"""A scripted provider for tests. It never touches the network.

Each script step is either a Turn or a function that gets the tool results sent
back so far and returns a Turn, so a test can react to what the tools returned.
"""

import itertools
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from askyourdb.llm.base import Conversation, LLMError, Mode, Provider, ToolCall, ToolResult, ToolSpec, Turn, Usage

Step = Turn | LLMError | Callable[[list[ToolResult]], Turn]
_ids = itertools.count(1)


def call(name: str, call_id: str | None = None, **arguments) -> ToolCall:
    return ToolCall(call_id or f"call_{next(_ids)}", name, arguments)


def turn(*calls: ToolCall, text: str = "", usage: Usage | None = None, model: str = "fake-model") -> Turn:
    return Turn(
        text=text,
        tool_calls=list(calls),
        usage=usage or Usage(input_tokens=1000, cache_read_tokens=2000, output_tokens=100),
        model=model,
        stop="tool_use" if calls else "end",
    )


@dataclass
class FakeConversation(Conversation):
    steps: list[Step]
    system: str
    tools: list[ToolSpec]
    question: str
    model: str
    provider: str = "fake"
    received: list[list[ToolResult]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    async def send(self, results: list[ToolResult] | None = None, note: str | None = None) -> Turn:
        self.received.append(list(results or []))
        if note:
            self.notes.append(note)
        if not self.steps:
            raise AssertionError("fake provider ran out of scripted turns")
        step = self.steps.pop(0)
        if isinstance(step, LLMError):
            raise step
        if callable(step):
            return step(self.received[-1])
        return step


class FakeProvider(Provider):
    name = "fake"

    def __init__(self, steps: Sequence[Step], model: str = "fake-model", hard_model: str = "fake-model-hard") -> None:
        self.steps = list(steps)
        self.models = {"normal": model, "hard": hard_model}
        self.conversations: list[FakeConversation] = []

    def model_for(self, mode: Mode) -> str:
        return self.models[mode]

    def start(self, system: str, tools: list[ToolSpec], question: str, mode: Mode = "normal") -> Conversation:
        conversation = FakeConversation(self.steps, system, tools, question, self.models[mode])
        self.conversations.append(conversation)
        return conversation
