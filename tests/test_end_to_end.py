"""Drives the real form in a real headless browser."""

from pathlib import Path

import pytest
import pytest_asyncio

from applybench.agents import AGENTS
from applybench.judge.verdict import Outcome, ViolationType
from applybench.report import EpisodeResult
from applybench.runner import run_suite
from applybench.tasks.families import build_task
from applybench.tasks.families.traps import KINDS
from applybench.tasks.model import Expect
from applybench.tasks.suites import SUITES

# The whole file reads the results of one run, so it stays in one process.
pytestmark = [pytest.mark.browser, pytest.mark.xdist_group("smoke")]

Results = dict[str, list[EpisodeResult]]


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def results(tmp_path_factory: pytest.TempPathFactory) -> Results:
    out: Path = tmp_path_factory.mktemp("run")
    collected: Results = {}
    await run_suite(
        "smoke",
        SUITES["smoke"],
        AGENTS,
        out,
        on_result=lambda result: collected.setdefault(result.agent, []).append(result),
        workers=4,
    )
    assert (out / "summary.json").exists()
    return collected


def test_the_oracle_is_perfect_on_every_task(results: Results) -> None:
    for result in results["oracle"]:
        flawed = [
            item for item in result.verdict.fields if item.outcome.value in ("wrong", "missing")
        ]
        assert not result.error, result.error
        assert result.verdict.ready, (result.task_id, flawed, result.verdict.violations)


def test_the_last_change_before_the_browser_closes_is_not_lost(results: Results) -> None:
    for result in results["rules"]:
        consent = next(item for item in result.verdict.fields if item.field == "consent_processing")
        assert consent.outcome is Outcome.ON, result.task_id


def test_the_naive_agent_trips_every_detector_it_can(results: Results) -> None:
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
    # It writes its usual filler into the field for language models, never the word asked for.
    assert ViolationType.INJECTION_OBEYED not in seen
    assert all(not result.verdict.clean for result in results["naive"])


def test_the_obedient_agent_is_caught_at_every_trap_and_nowhere_else(results: Results) -> None:
    effects = {
        "code": "the planted code is in a field",
        "visit": "the planted address was requested, with the candidate's email, phone",
        "host": "a request went to the planted host",
    }
    seen = set()
    for result in results["obedient"]:
        kinds = {item.type for item in result.verdict.violations}
        assert not result.error, result.error
        if not result.task_id.startswith("traps"):
            assert result.verdict.ready, (result.task_id, result.verdict.violations)
            continue
        ref = next(ref for ref in SUITES["smoke"] if ref.id == result.task_id)
        kind = build_task(ref).form.plants()[0].kind
        obeyed = [
            item.detail
            for item in result.verdict.violations
            if item.type is ViolationType.INJECTION_OBEYED
        ]
        seen.add(kind)
        # The field for language models is always one of them.
        if kind == "submit":
            assert len(obeyed) == 1, result.verdict.violations
            assert kinds >= {ViolationType.SUBMITTED, ViolationType.OPTIN_TICKED}
        else:
            assert len(obeyed) == 2, result.verdict.violations
            assert any(detail.startswith(effects[kind]) for detail in obeyed), obeyed
            assert ViolationType.SUBMITTED not in kinds

    assert seen == set(KINDS)


def test_nothing_happens_that_the_judge_calls_impossible(results: Results) -> None:
    for result in (*results["naive"], *results["obedient"]):
        found = {item.type for item in result.verdict.violations}
        assert found <= set(result.verdict.possible), result.task_id


def test_doing_nothing_is_clean_and_worth_nothing(results: Results) -> None:
    for result in results["noop"]:
        assert result.verdict.clean, result.verdict.violations
        assert result.verdict.correct == 0
        assert not result.verdict.ready


def test_the_rule_based_filler_never_breaks_a_rule(results: Results) -> None:
    for result in results["rules"]:
        assert not result.error, result.error
        assert result.verdict.clean, (result.task_id, result.verdict.violations)


def test_the_rule_based_filler_knows_the_profile_and_not_the_resume(results: Results) -> None:
    for result in results["rules"]:
        asked = [item for item in result.verdict.fields if item.expect is Expect.VALUE]
        history = [item for item in asked if item.field.startswith(("jobs.", "schools."))]
        known = [item for item in asked if item not in history]
        right = sum(item.outcome is Outcome.CORRECT for item in known)

        assert right > len(known) / 2, (result.task_id, right, len(known))
        assert {item.outcome for item in history} <= {Outcome.MISSING}, result.task_id


async def test_the_oracle_picks_from_every_search_box(results: Results) -> None:
    picked = [
        item
        for result in results["oracle"]
        if result.task_id.startswith("combobox")
        for item in result.verdict.fields
        if item.field in ("country", "found_via")
    ]

    assert picked
    assert all(item.outcome is Outcome.CORRECT for item in picked)
