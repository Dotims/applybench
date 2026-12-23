"""Verdicts made again from the record alone."""

import json
from pathlib import Path

import pytest

from applybench.agents.oracle import OracleAgent
from applybench.bundle import Bundle
from applybench.rejudge import judge_again, judge_version
from applybench.runner import run_suite, unjudged
from applybench.tasks.suites import SUITES, part

REFS = {ref.id: ref for ref in SUITES["smoke"]}
RUNS = sorted(plan.parent for plan in Path("results").glob("*/plan.json"))


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.name)
def test_every_published_verdict_follows_from_its_record(run: Path) -> None:
    for result in Bundle(run).results():
        assert judge_again(REFS[result.task_id], result) == result.verdict, result.task_id


@pytest.mark.browser
@pytest.mark.xdist_group("oracle")
async def test_a_result_says_which_resume_was_handed_out(tmp_path: Path) -> None:
    refs = part(SUITES["smoke"], ["classic-en-1"])
    await run_suite("smoke", refs, {"oracle": OracleAgent}, tmp_path, only=["classic-en-1"])

    (result,) = Bundle(tmp_path).results()
    (upload,) = [event for event in result.events if event.kind == "upload"]
    assert result.resume_sha256 == upload.detail["sha256"]
    # Another machine can pack the same resume into other bytes. The upload is right all the same.
    told = json.dumps(result.model_dump(mode="json")).replace(result.resume_sha256, "f" * 64)
    other = type(result).model_validate_json(told)
    assert judge_again(refs[0], other).ready
    assert not judge_again(refs[0], other.model_copy(update={"resume_sha256": ""})).ready


def test_a_run_without_a_judge_is_judged_the_same_way_later() -> None:
    ref = REFS["classic-en-1"]
    outcome = unjudged(ref, "the browser broke")
    (old,) = [
        it for it in Bundle(RUNS[-1]).results() if it.task_id == ref.id and it.agent == "noop"
    ]
    result = old.model_copy(update=dict(outcome))

    assert judge_again(ref, result) == outcome.verdict


def test_a_changed_judge_has_another_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = judge_version()
    (tmp_path / "compare.py").write_text("changed = True\n")
    monkeypatch.setattr("applybench.rejudge.judging.__path__", [str(tmp_path)])
    judge_version.cache_clear()

    assert judge_version() != before
    judge_version.cache_clear()
