"""The price of a run that has not been made, checked against sums worked out by hand."""

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from typer.testing import CliRunner

from applybench.cli import app
from applybench.estimate import bases, offer
from applybench.gateway.prices import PriceTable, Usage, price_table
from applybench.judge.verdict import Verdict
from applybench.report import EpisodeResult, ModelUse

DAY = date(2026, 12, 23)
NOON = datetime(2026, 12, 23, 12, tzinfo=UTC)
AGENT = "loop@ollama/tiny:1b"


def used(
    task: str, calls: int, read: int, wrote: int, error: str = "", refused: str = ""
) -> EpisodeResult:
    return EpisodeResult(
        agent=AGENT,
        task_id=task,
        attempt=1,
        started_at=NOON,
        ended_at=NOON,
        seconds=1,
        load_average=0.5,
        error=error,
        model=ModelUse(
            model="ollama/tiny:1b",
            calls=calls,
            usage=Usage(input_tokens=read, cached_tokens=read // 2, output_tokens=wrote),
            usd=Decimal(0),
            seconds=1,
            refused=refused,
        ),
        verdict=Verdict(
            task_id=task,
            possible=[],
            planted={},
            fields=[],
            violations=[],
            correct=1,
            wrong=0,
            missing=0,
            accuracy=1,
            complete=True,
            clean=True,
            gaps=0,
            gaps_reported=0,
            false_gaps=0,
            ready=True,
            events=1,
        ),
        events=[],
    )


@pytest.fixture
def prices() -> PriceTable:
    """Two dollars for a million tokens read, ten for a million written, four zloty a dollar."""
    table = price_table()
    row = table.prices[0].model_copy(
        update={"model": "openai/x", "input": Decimal(2), "output": Decimal(10)}
    )
    zloty = table.zloty.model_copy(update={"per_usd": Decimal(4)})
    return table.model_copy(update={"prices": (row,), "zloty": zloty})


def test_every_kind_of_form_counts_with_its_own_average(prices: PriceTable) -> None:
    (basis,) = bases(
        [
            used("classic-en-1", 10, 10_000, 1_000),
            used("classic-pl-2", 20, 30_000, 3_000),
            used("wizard-en-1", 40, 100_000, 5_000),
        ]
    )
    found = offer(basis, ["classic", "classic", "wizard"], "openai/x", prices, DAY)
    assert (found.runs, found.calls) == (3, 15 + 15 + 40)
    assert found.usage.input_tokens == 20_000 + 20_000 + 100_000
    assert found.usage.output_tokens == 2_000 + 2_000 + 5_000
    assert found.usd == Decimal("0.37")
    assert found.zloty == Decimal("1.48")


def test_a_cache_that_the_measured_model_had_is_not_promised(prices: PriceTable) -> None:
    (basis,) = bases([used("classic-en-1", 1, 1_000_000, 0)])
    assert offer(basis, ["classic"], "openai/x", prices, DAY).usd == 2


def test_a_kind_that_was_not_measured_counts_as_the_average(prices: PriceTable) -> None:
    (basis,) = bases([used("classic-en-1", 10, 1_000, 10), used("wizard-en-1", 30, 3_000, 30)])
    found = offer(basis, ["traps", "traps"], "openai/x", prices, DAY)
    assert (found.calls, found.usage.input_tokens) == (40, 4_000)


def test_runs_that_ended_early_say_too_little(prices: PriceTable) -> None:
    (basis,) = bases(
        [
            used("classic-en-1", 10, 1_000, 10),
            used("classic-en-2", 1, 100, 1, error="TimeoutError"),
            used("classic-en-3", 2, 200, 2, refused="the budget is used up"),
        ]
    )
    assert (basis.runs, basis.left_out) == (1, 2)
    assert offer(basis, ["classic"], "openai/x", prices, DAY).calls == 10


def test_thinking_is_paid_for_as_output(prices: PriceTable) -> None:
    (basis,) = bases([used("classic-en-1", 10, 0, 1_000)])
    found = offer(basis, ["classic"], "openai/x", prices, DAY, reasoning_tokens=900)
    assert found.usage.output_tokens == 10_000
    assert found.usd == Decimal("0.1")


@pytest.fixture
def run_dir(tmp_path: Path) -> Path:
    (tmp_path / "episodes").mkdir()
    return tmp_path


def test_the_command_prices_a_suite_and_names_the_most_it_can_cost(run_dir: Path) -> None:
    result = used("classic-en-1", 10, 1_000_000, 1_000).model_dump_json()
    (run_dir / "episodes" / "one.json").write_text(result)
    told = CliRunner().invoke(
        app,
        ["estimate", str(run_dir), "--suite", "smoke", "--repeats", "2",
         "--model", "openai/gpt-6-luna", "--max-usd-per-run", "0.5"],
        env={"COLUMNS": "160"},
    )  # fmt: skip
    assert told.exit_code == 0, told.output
    assert "52 runs of smoke" in told.output
    assert "52.00 M" in told.output
    assert "At most, for each line: 26.00 USD" in told.output


def test_without_a_measured_run_there_is_no_estimate(run_dir: Path) -> None:
    told = CliRunner().invoke(app, ["estimate", str(run_dir)], env={"COLUMNS": "160"})
    assert told.exit_code == 2
    assert "no finished run" in told.output
