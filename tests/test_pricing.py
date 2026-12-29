import pytest

from askyourdb.llm.base import Usage
from askyourdb.llm.pricing import Price, PriceTable, load_prices

TABLE = PriceTable(
    models={
        "gpt-6-luna": Price(input=0.10, cache_write=0.125, cache_read=0.01, output=0.50),
        "gpt-6": Price(input=9, cache_write=9, cache_read=9, output=9),
    }
)


def test_cost_per_token_kind():
    usage = Usage(
        input_tokens=1_000_000, cache_write_tokens=1_000_000, cache_read_tokens=1_000_000, output_tokens=1_000_000
    )
    assert TABLE.cost("gpt-6-luna", usage) == pytest.approx(0.10 + 0.125 + 0.01 + 0.50)


def test_typical_question():
    # 3K uncached input, 6K from cache, 400 output
    usage = Usage(input_tokens=3000, cache_read_tokens=6000, output_tokens=400)
    assert TABLE.cost("gpt-6-luna", usage) == pytest.approx((3000 * 0.10 + 6000 * 0.01 + 400 * 0.50) / 1e6)


def test_dated_model_names_match_the_longest_prefix():
    assert TABLE.for_model("gpt-6-luna-2026-11-04") is TABLE.models["gpt-6-luna"]
    assert TABLE.for_model("gpt-6") is TABLE.models["gpt-6"]


def test_unknown_model_has_no_cost():
    assert TABLE.cost("mystery", Usage(input_tokens=10)) is None


def test_price_file_in_repo_covers_the_default_models():
    from askyourdb.config import Settings

    prices = load_prices("config/prices.toml")
    settings = Settings(_env_file=None)
    for model in (
        settings.anthropic_model,
        settings.anthropic_hard_model,
        settings.openai_model,
        settings.openai_hard_model,
        "claude-sonnet-5-5",  # refusal fallback target
    ):
        assert prices.for_model(model) is not None, model
    assert prices.models["claude-haiku-5-5"].input == 0.10


def test_missing_price_file(tmp_path):
    assert load_prices(tmp_path / "nope.toml").models == {}


def test_negative_prices_are_rejected():
    with pytest.raises(ValueError):
        Price(input=-1, cache_write=0, cache_read=0, output=0)
