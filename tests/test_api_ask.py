"""POST /ask and GET /history with the fake provider and the seeded SQLite file."""

import pytest
from httpx import ASGITransport, AsyncClient

from askyourdb.api.deps import get_provider_factory
from askyourdb.llm.base import LLMError
from askyourdb.llm.fake import FakeProvider, call, turn
from askyourdb.main import app

CITY_REVENUE = (
    "SELECT ship_city, SUM(total_amount) AS revenue FROM orders "
    "WHERE status <> 'cancelled' GROUP BY ship_city ORDER BY revenue DESC LIMIT 5"
)


class Providers:
    """Stands in for the provider factory and remembers which provider was asked for."""

    def __init__(self, *steps, error: LLMError | None = None) -> None:
        self.steps = steps
        self.error = error
        self.names: list[str] = []
        self.created: list[FakeProvider] = []

    def __call__(self, name: str) -> FakeProvider:
        self.names.append(name)
        if self.error:
            raise self.error
        provider = FakeProvider(list(self.steps))
        provider.name = name
        self.created.append(provider)
        return provider


@pytest.fixture
async def client(use_sqlite):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


def use(providers: Providers) -> Providers:
    app.dependency_overrides[get_provider_factory] = lambda: providers
    return providers


def answering(answer="Karachi is first.") -> Providers:
    return Providers(
        turn(call("run_query", sql=CITY_REVENUE)),
        turn(call("submit_answer", answer=answer, chart_type="bar", x="ship_city", y="revenue")),
    )


async def test_ask_returns_answer_sql_rows_chart_and_cost(client):
    providers = use(answering())
    response = await client.post("/ask", json={"question": "Top 5 cities by revenue last quarter"})

    assert response.status_code == 200
    body = response.json()
    assert body["id"] > 0
    assert body["status"] == "ok"
    assert body["answer"] == "Karachi is first."
    assert body["provider"] == "anthropic"  # the default from settings
    assert body["mode"] == "normal"
    assert body["columns"] == ["ship_city", "revenue"]
    assert body["rows"][0][0] == "Karachi"
    assert body["chart"] == {"type": "bar", "x": "ship_city", "y": "revenue"}
    assert body["usage"]["output_tokens"] == 200
    assert body["tool_calls"][0]["name"] == "run_query"
    assert providers.names == ["anthropic"]


async def test_ask_with_provider_and_mode(client):
    providers = use(answering())
    response = await client.post("/ask", json={"question": "q", "provider": "openai", "mode": "hard"})
    assert response.status_code == 200
    assert providers.names == ["openai"]
    assert response.json()["mode"] == "hard"
    assert response.json()["model"] == "fake-model"  # what the fake reports, not what was asked for


async def test_history_lists_and_returns_past_questions(client):
    use(answering("first"))
    first = (await client.post("/ask", json={"question": "first question"})).json()
    use(answering("second"))
    second = (await client.post("/ask", json={"question": "second question"})).json()

    listed = (await client.get("/history", params={"limit": 2})).json()
    assert [item["id"] for item in listed] == [second["id"], first["id"]]
    assert listed[0]["question"] == "second question"
    assert listed[0]["status"] == "ok" and listed[0]["row_count"] == 5

    entry = (await client.get(f"/history/{first['id']}")).json()
    assert entry["answer"] == "first"
    assert entry["sql"] == first["sql"]
    assert entry["rows"] == first["rows"]
    assert entry["chart"] == first["chart"]
    assert entry["usage"] == first["usage"]
    assert entry["tool_calls"] == first["tool_calls"]
    assert entry["created_at"]


async def test_blocked_question_is_answered_with_the_reason(client):
    use(
        Providers(
            turn(call("run_query", sql="DELETE FROM orders")),
            turn(call("submit_answer", answer="Read-only, can't delete.", chart_type="table", x="", y="")),
        )
    )
    response = await client.post("/ask", json={"question": "Delete all orders"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "blocked"
    assert body["blocked"]["code"] == "not_a_select"
    assert "SELECT" in body["blocked"]["message"]

    entry = (await client.get(f"/history/{body['id']}")).json()
    assert entry["status"] == "blocked" and entry["blocked"] == body["blocked"]


async def test_provider_not_configured(client):
    use(Providers(error=LLMError("not_configured", "Set OPENAI_API_KEY in .env to use OpenAI.", "openai")))
    response = await client.post("/ask", json={"question": "q", "provider": "openai"})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "not_configured"
    assert "OPENAI_API_KEY" in response.json()["detail"]["message"]


async def test_real_factory_without_openai_key(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    response = await client.post("/ask", json={"question": "q", "provider": "openai"})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "not_configured"


async def test_missing_credentials_during_the_run_are_not_saved(client):
    use(Providers(LLMError("not_configured", "No Anthropic credentials found.", "anthropic")))
    before = (await client.get("/history", params={"limit": 200})).json()
    response = await client.post("/ask", json={"question": "q"})
    assert response.status_code == 503
    assert response.json()["detail"]["id"] is None
    assert (await client.get("/history", params={"limit": 200})).json() == before


@pytest.mark.parametrize(("code", "status"), [("rate_limited", 429), ("unavailable", 502), ("bad_request", 502)])
async def test_provider_failure_is_reported_and_saved(client, code, status):
    use(Providers(LLMError(code, "it broke", "anthropic")))
    response = await client.post("/ask", json={"question": "q"})
    assert response.status_code == status
    detail = response.json()["detail"]
    assert detail["code"] == code and detail["message"] == "it broke"

    entry = (await client.get(f"/history/{detail['id']}")).json()
    assert entry["status"] == "error" and entry["error"]["code"] == code


@pytest.mark.parametrize(
    "body",
    [
        {"question": ""},
        {"question": "   "},
        {"question": "x" * 2001},
        {"question": "q", "provider": "gemini"},
        {"question": "q", "mode": "extreme"},
        {},
    ],
)
async def test_invalid_requests(client, body):
    use(answering())
    assert (await client.post("/ask", json=body)).status_code == 422


async def test_history_not_found(client):
    response = await client.get("/history/999999")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "not_found"


async def test_history_limit_is_bounded(client):
    assert (await client.get("/history", params={"limit": 0})).status_code == 422
    assert (await client.get("/history", params={"limit": 500})).status_code == 422
