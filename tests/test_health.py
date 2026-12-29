from httpx import ASGITransport, AsyncClient

from askyourdb.main import app
from tests.conftest import reset_caches


async def get_health():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.get("/health")


async def test_health_ok(use_sqlite):
    response = await get_health()
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["database"] == "ok"


async def test_health_reports_unreachable_database(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{(tmp_path / 'missing' / 'x.db').as_posix()}")
    reset_caches()
    try:
        response = await get_health()
    finally:
        reset_caches()
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "unreachable"}
