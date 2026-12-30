from pathlib import Path

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from askyourdb.main import mount_web


def make_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>AskYourDB</title>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('hi')", encoding="utf-8")
    return dist


def app_with_api() -> FastAPI:
    app = FastAPI()

    @app.get("/history")
    async def history() -> list[str]:
        return ["api"]

    return app


async def get(app: FastAPI, path: str):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.get(path)


async def test_serves_the_built_app(tmp_path):
    app = app_with_api()
    assert mount_web(app, make_dist(tmp_path))

    index = await get(app, "/")
    assert index.status_code == 200
    assert "<title>AskYourDB</title>" in index.text
    asset = await get(app, "/assets/app.js")
    assert asset.status_code == 200
    assert "javascript" in asset.headers["content-type"]


async def test_api_routes_win_over_the_static_files(tmp_path):
    app = app_with_api()
    mount_web(app, make_dist(tmp_path))

    response = await get(app, "/history")
    assert response.json() == ["api"]


async def test_unknown_file_is_a_404(tmp_path):
    app = app_with_api()
    mount_web(app, make_dist(tmp_path))

    assert (await get(app, "/nope.js")).status_code == 404


async def test_no_build_means_no_ui(tmp_path):
    app = app_with_api()
    assert not mount_web(app, tmp_path / "missing")

    assert (await get(app, "/")).status_code == 404
    assert (await get(app, "/history")).json() == ["api"]
