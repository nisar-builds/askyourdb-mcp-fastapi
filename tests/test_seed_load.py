"""Loading the dataset into a real database (SQLite here, Postgres in test_postgres.py)."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from askyourdb.db import make_engine
from askyourdb.seed import create_schema, generate, load, order_count
from tests.conftest import END_DATE


async def count(engine, table: str) -> int:
    async with engine.connect() as conn:
        return (await conn.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one()


async def test_loaded_counts_match_generated(seeded_sqlite, seed_data):
    engine = make_engine(seeded_sqlite)
    try:
        for name, rows in seed_data.tables():
            assert await count(engine, name) == len(rows), name
    finally:
        await engine.dispose()


async def test_revenue_in_db_matches_generated(seeded_sqlite, seed_data):
    engine = make_engine(seeded_sqlite)
    try:
        async with engine.connect() as conn:
            total = (await conn.execute(text("SELECT round(sum(total_amount), 2) FROM orders"))).scalar_one()
    finally:
        await engine.dispose()
    expected = sum(o["total_amount"] for o in seed_data.orders)
    assert abs(float(total) - float(expected)) < 0.05


async def test_load_refuses_to_overwrite_without_reset(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'x.db').as_posix()}")
    data = generate(100, END_DATE, seed=1)
    try:
        await create_schema(engine)
        await load(engine, data)
        with pytest.raises(SystemExit, match="--reset"):
            await load(engine, data)
        counts = await load(engine, generate(50, END_DATE, seed=2), reset=True)
        assert counts["orders"] == 50
        assert await count(engine, "orders") == 50
    finally:
        await engine.dispose()


async def test_order_count(tmp_path):
    engine = make_engine(f"sqlite+aiosqlite:///{(tmp_path / 'x.db').as_posix()}")
    try:
        await create_schema(engine)
        assert await order_count(engine) == 0
        await load(engine, generate(100, END_DATE, seed=1))
        assert await order_count(engine) == 100
    finally:
        await engine.dispose()


async def test_foreign_keys_are_enforced(seeded_sqlite):
    engine = make_engine(seeded_sqlite)
    try:
        with pytest.raises(IntegrityError):
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        "INSERT INTO order_items (id, order_id, product_id, quantity, unit_price, discount, line_total) "
                        "VALUES (999999, 999999, 1, 1, 1, 0, 1)"
                    )
                )
    finally:
        await engine.dispose()
