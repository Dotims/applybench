import base64
from contextlib import suppress
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import JsonValue

from applybench.gateway.budget import (
    LARGEST_IMAGE,
    SMALLEST_IMAGE,
    Budget,
    BudgetError,
    Gauge,
    Ledger,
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


def test_what_was_spent_is_still_spent_after_a_new_start(tmp_path: Path) -> None:
    book, cap = tmp_path / "spending.jsonl", Decimal("0.10")
    first = Budget(usd=cap, ledger=Ledger(book))
    with first.booked(Decimal("0.05")) as call:
        call.actual = Decimal("0.02")
    with pytest.raises(UnbilledError), first.booked(Decimal("0.05")):
        raise UnbilledError
    assert Budget(usd=cap, ledger=Ledger(book)).spent == Decimal("0.02")

    # The machine goes down in the middle of a call, and in the middle of a line.
    first.booked(Decimal("0.07")).__enter__()
    with book.open("a") as torn:
        torn.write('{"call": 9, "us')
    again = Budget(usd=cap, ledger=Ledger(book))
    assert again.spent == Decimal("0.09")
    with pytest.raises(BudgetError), again.booked(Decimal("0.02")):
        pass


def test_a_line_after_a_torn_one_can_be_read(tmp_path: Path) -> None:
    book = tmp_path / "spending.jsonl"
    book.write_text('{"call": 1, "usd": "0.01"}\n{"call": 2, "us')
    with Budget(ledger=Ledger(book)).booked(Decimal("0.02")):
        pass
    assert Ledger(book).spent == Decimal("0.03")


def test_calls_that_cost_nothing_leave_no_book(tmp_path: Path) -> None:
    book = tmp_path / "spending.jsonl"
    with Budget(ledger=Ledger(book)).booked(Decimal(0)):
        pass
    assert not book.exists()


@given(st.text())
def test_a_prompt_cannot_have_more_tokens_than_bytes(text: str) -> None:
    body: JsonValue = {"messages": [{"role": "user", "content": text}]}
    assert most_tokens(body, hidden=10) >= len(text.encode()) + 10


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
    kind, _, data = url.removeprefix("data:").partition(";base64,")
    source: JsonValue = {"type": "base64", "media_type": kind, "data": data}
    shown: list[JsonValue] = [
        {"type": "image_url", "image_url": {"url": url}},
        {"type": "input_image", "image_url": url},
        {"type": "computer_screenshot", "image_url": url},
        {"type": "image", "source": source},
        {"type": "image", "mime_type": kind, "data": data},
    ]
    for picture in shown:
        # The words around it count as well.
        assert tokens <= most_tokens(picture) <= tokens + 60


def test_a_link_next_to_a_text_does_not_hide_it() -> None:
    part: JsonValue = {"type": "text", "text": "x" * 5000, "image_url": png(1, 1)}
    assert most_tokens(part) >= 5000


def told(*texts: str) -> list[JsonValue]:
    return [{"role": "user", "content": text} for text in texts]


def test_only_what_is_new_in_a_conversation_has_to_be_guessed() -> None:
    gauge = Gauge()
    around: JsonValue = {"system": "s" * 4000}
    assert gauge.most(told("a" * 9000), around, 100) >= 13_100
    gauge.learn(told("a" * 9000), around, 2_500)

    longer = told("a" * 9000, "b" * 50)
    assert 2_550 <= gauge.most(longer, around, 100) < 2_700
    # A mark for the cache moves on without changing the text.
    first, *rest = longer
    assert isinstance(first, dict)
    marked: list[JsonValue] = [{**first, "cache_control": {"type": "ephemeral"}}, *rest]
    assert gauge.most(marked, around, 100) < 2_700


@pytest.mark.parametrize(
    ("before", "around"),
    [(told("other" * 2000, "b"), {"system": "s"}), (told("a" * 9000, "b"), {"system": "t"})],
)
def test_a_conversation_that_was_changed_is_counted_from_the_start(
    before: list[JsonValue], around: JsonValue
) -> None:
    gauge = Gauge()
    gauge.learn(told("a" * 9000), {"system": "s"}, 10)
    assert gauge.most(before, around, 0) >= 9_000
