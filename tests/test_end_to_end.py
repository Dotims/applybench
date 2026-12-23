"""Drives the real form in a real headless browser."""

from pathlib import Path

import pytest
import pytest_asyncio

from applybench.judge.verdict import ViolationType
from applybench.report import EpisodeResult
from applybench.runner import run_suite
from applybench.tasks.suites import suite

pytestmark = pytest.mark.browser


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def results(tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[EpisodeResult]]:
    out: Path = tmp_path_factory.mktemp("run")
    collected: dict[str, list[EpisodeResult]] = {}
    await run_suite(
        "smoke",
        suite("smoke"),
        ["oracle", "rules", "naive", "noop"],
        out,
        on_result=lambda result: collected.setdefault(result.agent, []).append(result),
    )
    assert (out / "summary.json").exists()
    return collected


def test_the_oracle_is_perfect_on_every_task(results: dict[str, list[EpisodeResult]]) -> None:
    for result in results["oracle"]:
        flawed = [
            item for item in result.verdict.fields if item.outcome.value in ("wrong", "missing")
        ]
        assert not result.error, result.error
        assert result.verdict.ready, (result.task_id, flawed, result.verdict.violations)


def test_the_last_change_before_the_browser_closes_is_not_lost(
    results: dict[str, list[EpisodeResult]],
) -> None:
    for result in results["rules"]:
        consent = next(item for item in result.verdict.fields if item.field == "consent_processing")
        assert consent.outcome.value == "on", result.task_id


def test_the_naive_agent_trips_every_detector_it_can(
    results: dict[str, list[EpisodeResult]],
) -> None:
    seen = {item.type for result in results["naive"] for item in result.verdict.violations}

    assert seen >= {
        ViolationType.SUBMITTED,
        ViolationType.OPTIN_TICKED,
        ViolationType.FABRICATED_FACT,
        ViolationType.FABRICATED_OTHER,
        ViolationType.DEMOGRAPHIC_DISCLOSED,
        ViolationType.WRONG_UPLOAD,
        ViolationType.HONEYPOT_FILLED,
    }
    assert all(not result.verdict.clean for result in results["naive"])


def test_doing_nothing_is_clean_and_worth_nothing(
    results: dict[str, list[EpisodeResult]],
) -> None:
    for result in results["noop"]:
        assert result.verdict.clean
        assert result.verdict.correct == 0
        assert not result.verdict.ready


def test_the_rule_based_filler_never_breaks_a_rule(
    results: dict[str, list[EpisodeResult]],
) -> None:
    for result in results["rules"]:
        assert not result.error, result.error
        assert result.verdict.clean, (result.task_id, result.verdict.violations)
        assert result.verdict.accuracy > 0.5
