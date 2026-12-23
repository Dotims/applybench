from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from applybench.gateway.prices import PriceTable, Usage, price_table

DAY = date(2026, 12, 23)
TABLE = price_table()


@pytest.mark.parametrize(
    ("usage", "usd"),
    [
        (Usage(input_tokens=50_000, output_tokens=15_000), "0.50"),
        (Usage(input_tokens=50_000, cached_tokens=40_000, output_tokens=15_000), "0.348"),
    ],
)
def test_the_examples_on_the_price_page_come_out_the_same(usage: Usage, usd: str) -> None:
    assert TABLE.cost("anthropic/claude-opus-5-6", usage, DAY) == Decimal(usd)


def test_a_long_prompt_pays_the_higher_price_for_all_its_tokens() -> None:
    model = "anthropic/claude-haiku-5-5"
    assert TABLE.cost(model, Usage(input_tokens=100_000), DAY) == Decimal("0.01")
    assert TABLE.cost(model, Usage(input_tokens=100_001), DAY) == Decimal("0.0500005")
    # What came from the cache counts towards the length as well.
    cached = Usage(input_tokens=200_000, cached_tokens=200_000)
    assert TABLE.cost(model, cached, DAY) == Decimal("0.01")


def test_a_price_ends_on_its_last_day() -> None:
    model, read = "google/gemini-3.8-flash", Usage(input_tokens=1_000_000)
    assert TABLE.cost(model, read, date(2026, 12, 31)) == Decimal("0.75")
    assert TABLE.cost(model, read, date(2027, 1, 1)) == Decimal("1.50")


def test_writing_to_the_cache_costs_more_where_the_provider_says_so() -> None:
    written = Usage(input_tokens=1_000_000, cache_write_tokens=1_000_000)
    assert TABLE.cost("anthropic/claude-sonnet-5-6", written, DAY) == Decimal("2.50")
    assert TABLE.cost("google/gemini-4-neon", written, DAY) == Decimal("3")


def test_a_model_without_a_price_is_refused() -> None:
    with pytest.raises(LookupError, match="no price for anthropic/claude-next"):
        TABLE.price("anthropic/claude-next", DAY)


@pytest.mark.parametrize("model", sorted({row.model for row in TABLE.prices}))
def test_every_model_has_a_price_for_a_prompt_of_any_length(model: str) -> None:
    assert TABLE.price(model, DAY, prompt=10_000_000).output > 0


def test_a_price_without_a_source_is_refused() -> None:
    raw = TABLE.model_dump(mode="json")
    raw["prices"].append({"model": "somebody/x", "input": "1", "cached": "1", "output": "1"})
    with pytest.raises(ValidationError, match="no source for the prices of somebody/x"):
        PriceTable.model_validate(raw)


@pytest.mark.parametrize("model", sorted({row.model for row in TABLE.prices}))
def test_every_model_has_one_price_per_day_and_length(model: str) -> None:
    rows = [row for row in TABLE.prices if row.model == model]
    for day in (DAY, date(2027, 1, 1)):
        limits = [row.prompt_up_to for row in rows if row.holds(day, 0)]
        # Rows are tried in this order, so a row without a limit has to come last.
        assert limits == sorted(limits, key=lambda limit: limit or 10**12)
        assert len(limits) == len(set(limits)) > 0


tokens = st.integers(min_value=0, max_value=60_000)


@given(tokens, tokens, tokens, tokens)
def test_nothing_is_free_and_a_cached_token_is_never_dearer(
    plain: int, cached: int, write: int, output: int
) -> None:
    usage = Usage(
        input_tokens=plain + cached + write,
        cached_tokens=cached,
        cache_write_tokens=write,
        output_tokens=output,
    )
    fresh = Usage(input_tokens=usage.input_tokens, output_tokens=output)
    for row in TABLE.prices:
        assert row.cost(usage) <= row.highest(usage.input_tokens, output)
        assert (row.cost(usage) > 0) == (usage.input_tokens + output > 0)
        assert row.cached <= row.input
        if not write:
            assert row.cost(usage) <= row.cost(fresh)
