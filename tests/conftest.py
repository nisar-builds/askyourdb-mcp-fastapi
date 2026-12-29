from datetime import date

import pytest

from askyourdb import db
from askyourdb.config import get_settings
from askyourdb.seed import SeedData, create_schema, generate, load
from askyourdb.tools import get_tools

END_DATE = date(2026, 12, 31)
N_ORDERS = 2_000


def reset_caches() -> None:
    get_settings.cache_clear()
    db.reader_engine.cache_clear()
    db.app_engine.cache_clear()
    get_tools.cache_clear()


@pytest.fixture(scope="session")
def seed_data() -> SeedData:
    return generate(N_ORDERS, END_DATE, seed=7)


@pytest.fixture(scope="session")
def sqlite_url(tmp_path_factory) -> str:
    path = tmp_path_factory.mktemp("db") / "retail.db"
    return f"sqlite+aiosqlite:///{path.as_posix()}"


@pytest.fixture(scope="session")
async def seeded_sqlite(sqlite_url, seed_data) -> str:
    """A SQLite file with the schema and the test dataset loaded."""
    engine = db.make_engine(sqlite_url)
    await create_schema(engine)
    await load(engine, seed_data)
    await engine.dispose()
    return sqlite_url


@pytest.fixture
def use_sqlite(monkeypatch, seeded_sqlite):
    """Point both roles at the seeded SQLite file for the duration of a test."""
    monkeypatch.setenv("DATABASE_URL", seeded_sqlite)
    monkeypatch.setenv("APP_DATABASE_URL", seeded_sqlite)
    reset_caches()
    yield seeded_sqlite
    reset_caches()
