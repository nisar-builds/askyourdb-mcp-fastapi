"""Both providers against a fake HTTP transport: request shape, parsing, retries and errors.

No request leaves the machine; httpx2.MockTransport answers in place of the APIs.
"""

import json
from types import SimpleNamespace

import anthropic as anthropic_sdk
import httpx2
import pytest
from anthropic import AsyncAnthropic
from anthropic import DefaultAsyncHttpxClient as AnthropicHttp
from openai import AsyncOpenAI
from openai import DefaultAsyncHttpxClient as OpenAIHttp

from askyourdb.config import Settings
from askyourdb.llm import make_provider
from askyourdb.llm.anthropic_provider import AnthropicProvider, _content_to_echo
from askyourdb.llm.base import LLMError, ToolResult, ToolSpec
from askyourdb.llm.openai_provider import OpenAIProvider

TOOLS = [ToolSpec("run_query", "Run one SELECT.", {"type": "object", "properties": {"sql": {"type": "string"}}})]
SYSTEM = "You answer questions.\n\n# Database schema\n..."


class FakeAPI:
    """Replies from a list, one per request, and keeps the requests for inspection."""

    def __init__(self, *replies: tuple[int, dict]) -> None:
        self.replies = list(replies)
        self.requests: list[httpx2.Request] = []

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        status, body = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        # Tell the SDK to retry right away instead of backing off for seconds.
        return httpx2.Response(status, json=body, headers={"retry-after-ms": "1"})

    def body(self, i: int = -1) -> dict:
        return json.loads(self.requests[i].content)


# --- Anthropic ---------------------------------------------------------------------


def anthropic_message(content, stop_reason="tool_use", model="claude-haiku-5-5", **usage) -> dict:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": 40,
            "output_tokens": 30,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 1800,
        }
        | usage,
    }


TOOL_USE = [
    {"type": "thinking", "thinking": "", "signature": "sig-1"},
    {"type": "tool_use", "id": "toolu_1", "name": "run_query", "input": {"sql": "SELECT 1"}},
]
ANSWER = [{"type": "text", "text": "Karachi leads."}]


def anthropic(api: FakeAPI, **kwargs) -> AnthropicProvider:
    client = AsyncAnthropic(
        api_key="test-key",
        http_client=AnthropicHttp(transport=httpx2.MockTransport(api.handler)),
        max_retries=kwargs.pop("max_retries", 2),
    )
    return AnthropicProvider(
        None, "claude-haiku-5-5", kwargs.pop("hard_model", "claude-sonnet-5-6"), client=client, **kwargs
    )


async def test_anthropic_request_shape_and_tool_call():
    api = FakeAPI((200, anthropic_message(TOOL_USE)))
    conversation = anthropic(api, effort="low").start(SYSTEM, TOOLS, "Top cities?")
    turn = await conversation.send()

    body = api.body()
    assert api.requests[0].url.path == "/v1/messages"
    assert body["model"] == "claude-haiku-5-5"
    assert body["system"] == [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}]
    assert body["cache_control"] == {"type": "ephemeral"}
    assert body["output_config"] == {"effort": "low"}
    assert body["thinking"] == {"type": "adaptive"}
    assert body["tool_choice"] == {"type": "auto"}
    assert body["tools"] == [
        {"name": "run_query", "description": "Run one SELECT.", "input_schema": TOOLS[0].input_schema}
    ]
    assert body["messages"] == [{"role": "user", "content": "Top cities?"}]
    assert "temperature" not in body
    assert "anthropic-beta" not in api.requests[0].headers

    assert turn.stop == "tool_use"
    assert [(c.id, c.name, c.arguments) for c in turn.tool_calls] == [("toolu_1", "run_query", {"sql": "SELECT 1"})]
    assert turn.usage.input_tokens == 40 and turn.usage.cache_read_tokens == 1800 and turn.usage.output_tokens == 30
    assert turn.model == "claude-haiku-5-5"


async def test_anthropic_sends_history_back_unchanged_with_tool_results():
    api = FakeAPI((200, anthropic_message(TOOL_USE)), (200, anthropic_message(ANSWER, stop_reason="end_turn")))
    conversation = anthropic(api).start(SYSTEM, TOOLS, "Top cities?")
    await conversation.send()
    turn = await conversation.send([ToolResult("toolu_1", '{"rows": []}', is_error=False)], note="Budget used up.")

    messages = api.body()["messages"]
    assert len(messages) == 3
    # The assistant turn goes back as it came, thinking block and signature included.
    assert messages[1]["role"] == "assistant"
    assert messages[1]["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig-1"}
    assert messages[1]["content"][1]["id"] == "toolu_1"
    assert messages[2] == {
        "role": "user",
        "content": [
            {"type": "tool_result", "tool_use_id": "toolu_1", "content": '{"rows": []}', "is_error": False},
            {"type": "text", "text": "Budget used up."},
        ],
    }
    assert turn.stop == "end" and turn.text == "Karachi leads." and turn.tool_calls == []


async def test_anthropic_hard_mode_uses_sonnet_with_refusal_fallback():
    api = FakeAPI((200, anthropic_message(ANSWER, stop_reason="end_turn", model="claude-sonnet-5-6")))
    conversation = anthropic(api, hard_effort="high").start(SYSTEM, TOOLS, "Hard one", mode="hard")
    await conversation.send()

    body = api.body()
    assert body["model"] == "claude-sonnet-5-6"
    assert body["fallbacks"] == "default"
    assert body["output_config"] == {"effort": "high"}
    assert "server-side-fallback-2026-07-01" in api.requests[0].headers["anthropic-beta"]


async def test_anthropic_no_fallback_for_haiku_or_when_disabled():
    for provider_kwargs in ({"hard_model": "claude-haiku-5-5"}, {"refusal_fallback": False}):
        api = FakeAPI((200, anthropic_message(ANSWER, stop_reason="end_turn")))
        await anthropic(api, **provider_kwargs).start(SYSTEM, TOOLS, "q", mode="hard").send()
        assert "fallbacks" not in api.body()
        assert "anthropic-beta" not in api.requests[0].headers


async def test_anthropic_retries_429_then_succeeds():
    api = FakeAPI((429, {"type": "error", "error": {"type": "rate_limit_error", "message": "slow down"}}),
                  (200, anthropic_message(ANSWER, stop_reason="end_turn")))  # fmt: skip
    turn = await anthropic(api).start(SYSTEM, TOOLS, "q").send()
    assert len(api.requests) == 2
    assert turn.text == "Karachi leads."


async def test_anthropic_retries_5xx_then_succeeds():
    api = FakeAPI((529, {"type": "error", "error": {"type": "overloaded_error", "message": "busy"}}),
                  (200, anthropic_message(ANSWER, stop_reason="end_turn")))  # fmt: skip
    await anthropic(api).start(SYSTEM, TOOLS, "q").send()
    assert len(api.requests) == 2


@pytest.mark.parametrize(
    ("status", "error_type", "code"),
    [
        (429, "rate_limit_error", "rate_limited"),
        (500, "api_error", "unavailable"),
        (401, "authentication_error", "not_configured"),
        (400, "invalid_request_error", "bad_request"),
    ],
)
async def test_anthropic_errors_after_retries(status, error_type, code):
    api = FakeAPI((status, {"type": "error", "error": {"type": error_type, "message": "nope"}}))
    with pytest.raises(LLMError) as exc:
        await anthropic(api, max_retries=1).start(SYSTEM, TOOLS, "q").send()
    assert exc.value.code == code
    assert exc.value.provider == "anthropic"
    retried = status in (429, 500)
    assert len(api.requests) == (2 if retried else 1)


@pytest.mark.parametrize(
    ("stop_reason", "code"), [("refusal", "refused"), ("max_tokens", "incomplete"), ("pause_turn", "incomplete")]
)
async def test_anthropic_stop_reasons_that_end_the_run(stop_reason, code):
    api = FakeAPI((200, anthropic_message(ANSWER, stop_reason=stop_reason)))
    with pytest.raises(LLMError) as exc:
        await anthropic(api).start(SYSTEM, TOOLS, "q").send()
    assert exc.value.code == code


async def test_anthropic_schema_enforcement_failure_is_resent_once():
    api = FakeAPI(
        (200, anthropic_message(TOOL_USE, stop_reason="schema_enforcement_failed")),
        (200, anthropic_message(TOOL_USE)),
    )
    conversation = anthropic(api).start(SYSTEM, TOOLS, "q")
    turn = await conversation.send()
    assert len(api.requests) == 2
    assert turn.stop == "tool_use"
    # The discarded turn never made it into the conversation.
    assert len(conversation.messages) == 2


def test_after_a_fallback_only_the_new_models_blocks_are_echoed():
    content = [
        SimpleNamespace(type="thinking"),
        SimpleNamespace(type="text"),
        SimpleNamespace(type="tool_use"),
        SimpleNamespace(type="fallback"),
        SimpleNamespace(type="thinking"),
        SimpleNamespace(type="tool_use"),
    ]
    echoed = [b.type for b in _content_to_echo(content)]
    assert echoed == ["text", "fallback", "thinking", "tool_use"]
    assert _content_to_echo(content[4:]) == content[4:]


class NoCredentialsClient:
    """Behaves like AsyncAnthropic when it finds no key and no `ant auth login` profile."""

    class messages:
        @staticmethod
        async def create(**_):
            raise TypeError("Could not resolve authentication method. Expected one of api_key, auth_token, ...")


async def test_anthropic_without_any_credentials():
    provider = AnthropicProvider(None, "claude-haiku-5-5", "claude-sonnet-5-6", client=NoCredentialsClient())
    with pytest.raises(LLMError) as exc:
        await provider.start(SYSTEM, TOOLS, "q").send()
    assert exc.value.code == "not_configured"
    assert "ant auth login" in exc.value.message


def test_anthropic_bad_profile(monkeypatch):
    def broken_client(**_):
        raise anthropic_sdk.CredentialsError("Config file not found (profile 'work')")

    monkeypatch.setattr("askyourdb.llm.anthropic_provider.AsyncAnthropic", broken_client)
    with pytest.raises(LLMError) as exc:
        make_provider("anthropic", Settings(_env_file=None))
    assert exc.value.code == "not_configured"
    assert "profile 'work'" in exc.value.message


# --- OpenAI ------------------------------------------------------------------------


def openai_response(output, status="completed", model="gpt-6-luna", input_tokens=2000, cached=1500, **extra) -> dict:
    return {
        "id": "resp_1",
        "object": "response",
        "created_at": 1767000000,
        "model": model,
        "status": status,
        "output": output,
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {
            "input_tokens": input_tokens,
            "input_tokens_details": {"cached_tokens": cached},
            "output_tokens": 80,
            "output_tokens_details": {"reasoning_tokens": 50},
            "total_tokens": input_tokens + 80,
        },
    } | extra


REASONING = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "opaque"}
FUNCTION_CALL = {
    "type": "function_call",
    "id": "fc_1",
    "call_id": "call_1",
    "name": "run_query",
    "arguments": '{"sql": "SELECT 1"}',
    "status": "completed",
}
MESSAGE = {
    "type": "message",
    "id": "msg_1",
    "role": "assistant",
    "status": "completed",
    "content": [{"type": "output_text", "text": "Karachi leads.", "annotations": []}],
}


def openai(api: FakeAPI, **kwargs) -> OpenAIProvider:
    client = AsyncOpenAI(
        api_key="test-key",
        http_client=OpenAIHttp(transport=httpx2.MockTransport(api.handler)),
        max_retries=kwargs.pop("max_retries", 2),
    )
    return OpenAIProvider(None, "gpt-6-luna", "gpt-6.2-sol", client=client, **kwargs)


async def test_openai_request_shape_and_tool_call():
    api = FakeAPI((200, openai_response([REASONING, FUNCTION_CALL])))
    turn = await openai(api, effort="low").start(SYSTEM, TOOLS, "Top cities?").send()

    body = api.body()
    assert api.requests[0].url.path == "/v1/responses"
    assert body["model"] == "gpt-6-luna"
    assert body["instructions"] == SYSTEM
    assert body["input"] == [{"role": "user", "content": "Top cities?"}]
    assert body["store"] is False
    assert body["reasoning"] == {"effort": "low"}
    assert body["prompt_cache_key"]
    assert body["tools"] == [
        {
            "type": "function",
            "name": "run_query",
            "description": "Run one SELECT.",
            "parameters": TOOLS[0].input_schema,
        }
    ]

    assert [(c.id, c.name, c.arguments) for c in turn.tool_calls] == [("call_1", "run_query", {"sql": "SELECT 1"})]
    # Cached tokens are split out of input_tokens.
    assert (turn.usage.input_tokens, turn.usage.cache_read_tokens, turn.usage.output_tokens) == (500, 1500, 80)


async def test_openai_sends_output_items_back_with_function_results():
    api = FakeAPI((200, openai_response([REASONING, FUNCTION_CALL])), (200, openai_response([MESSAGE])))
    conversation = openai(api).start(SYSTEM, TOOLS, "Top cities?")
    await conversation.send()
    turn = await conversation.send(
        [ToolResult("call_1", '{"rows": []}'), ToolResult("call_2", "blocked: no", is_error=True)], note="Finish now."
    )

    items = api.body()["input"]
    assert items[0] == {"role": "user", "content": "Top cities?"}
    assert items[1]["type"] == "reasoning" and items[1]["encrypted_content"] == "opaque"
    assert items[2]["type"] == "function_call" and items[2]["call_id"] == "call_1"
    assert items[3] == {"type": "function_call_output", "call_id": "call_1", "output": '{"rows": []}'}
    assert items[4] == {"type": "function_call_output", "call_id": "call_2", "output": '{"error": "blocked: no"}'}
    assert items[5] == {"role": "user", "content": "Finish now."}
    assert turn.text == "Karachi leads." and turn.stop == "end"


async def test_openai_hard_mode_model_and_effort():
    api = FakeAPI((200, openai_response([MESSAGE], model="gpt-6.2-sol")))
    turn = await openai(api, hard_effort="xhigh").start(SYSTEM, TOOLS, "q", mode="hard").send()
    assert api.body()["model"] == "gpt-6.2-sol"
    assert api.body()["reasoning"] == {"effort": "xhigh"}
    assert turn.model == "gpt-6.2-sol"


async def test_openai_bad_json_arguments_become_a_parse_error():
    bad = FUNCTION_CALL | {"arguments": "{not json"}
    turn = await openai(FakeAPI((200, openai_response([bad])))).start(SYSTEM, TOOLS, "q").send()
    assert turn.tool_calls[0].parse_error


async def test_openai_retries_429_then_succeeds():
    api = FakeAPI((429, {"error": {"message": "slow down", "type": "rate_limit"}}), (200, openai_response([MESSAGE])))
    turn = await openai(api).start(SYSTEM, TOOLS, "q").send()
    assert len(api.requests) == 2 and turn.text == "Karachi leads."


@pytest.mark.parametrize(
    ("status", "code", "attempts"),
    [(429, "rate_limited", 2), (503, "unavailable", 2), (401, "not_configured", 1), (400, "bad_request", 1)],
)
async def test_openai_errors_after_retries(status, code, attempts):
    api = FakeAPI((status, {"error": {"message": "nope", "type": "x"}}))
    with pytest.raises(LLMError) as exc:
        await openai(api, max_retries=1).start(SYSTEM, TOOLS, "q").send()
    assert exc.value.code == code and exc.value.provider == "openai"
    assert len(api.requests) == attempts


@pytest.mark.parametrize(("reason", "code"), [("max_output_tokens", "incomplete"), ("content_filter", "refused")])
async def test_openai_incomplete_response(reason, code):
    body = openai_response([], status="incomplete", incomplete_details={"reason": reason})
    with pytest.raises(LLMError) as exc:
        await openai(FakeAPI((200, body))).start(SYSTEM, TOOLS, "q").send()
    assert exc.value.code == code


async def test_openai_refusal_message():
    refusal = MESSAGE | {"content": [{"type": "refusal", "refusal": "I can't help with that."}]}
    with pytest.raises(LLMError) as exc:
        await openai(FakeAPI((200, openai_response([refusal])))).start(SYSTEM, TOOLS, "q").send()
    assert exc.value.code == "refused"


# --- configuration -----------------------------------------------------------------


def test_openai_without_key_is_not_configured():
    with pytest.raises(LLMError) as exc:
        make_provider("openai", Settings(openai_api_key=None, _env_file=None))
    assert exc.value.code == "not_configured"
    assert "OPENAI_API_KEY" in exc.value.message


def test_models_and_efforts_come_from_settings():
    settings = Settings(
        _env_file=None,
        anthropic_api_key="k",
        openai_api_key="k",
        anthropic_model="claude-x",
        anthropic_hard_model="claude-y",
        openai_model="gpt-x",
        openai_hard_model="gpt-y",
        openai_hard_effort="max",
    )
    anthropic_provider = make_provider("anthropic", settings)
    openai_provider = make_provider("openai", settings)
    assert (anthropic_provider.model_for("normal"), anthropic_provider.model_for("hard")) == ("claude-x", "claude-y")
    assert (openai_provider.model_for("normal"), openai_provider.model_for("hard")) == ("gpt-x", "gpt-y")
    assert openai_provider.efforts["hard"] == "max"


def test_unknown_provider():
    with pytest.raises(LLMError):
        make_provider("gemini", Settings(_env_file=None))


def test_blank_key_counts_as_missing():
    assert Settings(_env_file=None, openai_api_key="  ").api_key("openai") is None
