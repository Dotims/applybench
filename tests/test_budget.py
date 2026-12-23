import base64
from contextlib import suppress
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import JsonValue

from applybench.gateway.budget import (
    HIDDEN_TOKENS,
    LARGEST_IMAGE,
    SMALLEST_IMAGE,
    Budget,
    BudgetError,
    UnbilledError,
    most_tokens,
)

money = st.decimals(min_value=0, max_value=2, places=4)


@given(st.lists(st.tuples(money, st.integers(min_value=0, max_value=100))), money, money)
def test_a_cap_is_never_passed(
    calls: list[tuple[Decimal, int]], per_run: Decimal, for_all: Decimal
) -> None:
    suite = Budget(usd=for_all)
    runs = [Budget(usd=per_run) for _ in range(3)]
    for number, (worst, percent) in enumerate(calls):
        cost = worst * percent / 100
        with (
            suppress(BudgetError),
            runs[number % 3].booked(worst) as of_run,
            suite.booked(worst) as of_all,
        ):
            of_run.actual = of_all.actual = cost
    assert all(run.spent <= per_run for run in runs)
    assert suite.spent <= for_all


def test_calls_under_way_at_the_same_time_share_the_cap() -> None:
    budget = Budget(usd=Decimal("0.10"))
    with budget.booked(Decimal("0.06")) as first:
        with (
            pytest.raises(BudgetError, match=r"0\.040000 of 0\.10 are left"),
            budget.booked(Decimal("0.06")),
        ):
            pass
        first.actual = Decimal("0.01")
    with budget.booked(Decimal("0.06")):
        pass
    assert budget.spent == Decimal("0.07")


def test_the_number_of_calls_can_be_capped() -> None:
    budget = Budget(calls=2)
    for _ in range(2):
        with budget.booked(Decimal(0)):
            pass
    with pytest.raises(BudgetError, match="all 2 calls are used up"), budget.booked(Decimal(0)):
        pass


@pytest.mark.parametrize(("failure", "spent"), [(UnbilledError, "0"), (OSError, "0.05")])
def test_a_failed_call_counts_unless_it_was_free(failure: type[Exception], spent: str) -> None:
    budget = Budget(usd=Decimal("0.10"))
    with pytest.raises(failure), budget.booked(Decimal("0.05")):
        raise failure
    assert budget.spent == Decimal(spent)


@given(st.text())
def test_a_prompt_cannot_have_more_tokens_than_bytes(text: str) -> None:
    body: JsonValue = {"messages": [{"role": "user", "content": text}]}
    assert most_tokens(body) >= len(text.encode()) + HIDDEN_TOKENS


def png(width: int, height: int) -> str:
    head = b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4) + b"IHDR"
    data = head + width.to_bytes(4) + height.to_bytes(4) + b"\x00" * 300_000
    return "data:image/png;base64," + base64.b64encode(data).decode()


@pytest.mark.parametrize(
    ("url", "tokens"),
    [
        (png(1280, 720), SMALLEST_IMAGE + 2304),
        (png(1, 1), SMALLEST_IMAGE),
        (png(20_000, 20_000), LARGEST_IMAGE),
        ("data:image/jpeg;base64,AAAA", LARGEST_IMAGE),
        ("data:image/png;base64,?", LARGEST_IMAGE),
        ("https://example.com/cat.png", LARGEST_IMAGE),
    ],
)
def test_an_image_counts_by_its_size_and_not_by_its_letters(url: str, tokens: int) -> None:
    shown: JsonValue = [{"type": "image_url", "image_url": {"url": url}}]
    assert most_tokens(shown) == tokens + HIDDEN_TOKENS
