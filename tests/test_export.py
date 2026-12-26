"""The data of the site: who is ranked, what can be replayed and what must stay secret."""

import json
from datetime import timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from applybench.agents.obedient import ObedientAgent
from applybench.agents.rules import RulesAgent
from applybench.bundle import Bundle, Job
from applybench.cli import app
from applybench.export import Site, write_site
from applybench.judge.verdict import judge
from applybench.report import EpisodeResult, RunSummary, summarise
from applybench.runner import run_suite
from applybench.tasks.model import Expect, TaskRef
from applybench.tasks.suites import SUITES, part
from applybench.tracing import RunTrace
from tests.helpers import RESUME_SHA, name_of, perfect_log, task
from tests.test_report import NOON, episode, finished

TASK = "classic-en-1"
(REF,) = part(SUITES["smoke"], [TASK])


def made(out: Path, *results: EpisodeResult, filmed: bool = False, **more: object) -> Path:
    """The directory of a finished run with these results."""
    agents = sorted({result.agent for result in results})
    summary = RunSummary.model_validate(
        finished().model_dump()
        | {"contestants": agents, "filmed": filmed}
        | {"agents": [summarise(it, [r for r in results if r.agent == it]) for it in agents]}
        | more
    )
    bundle = Bundle(out)
    bundle.begin(summary, [], resume=False)
    for result in results:
        job = Job(result.agent, REF.model_copy(update={"alias": ""}), result.attempt)
        bundle.keep(job, result)
        RunTrace(result.agent, result.task_id, 1).finish(result, {}, bundle.trace(job))
        if filmed:
            bundle.frames(job).mkdir(parents=True)
    bundle.finish(summary)
    return out


def named(agent: str, **more: object) -> EpisodeResult:
    return episode(TASK, **more).model_copy(update={"agent": agent})  # type: ignore[arg-type]


def ranked(site: Site) -> list[tuple[str, float]]:
    (board,) = site.boards
    return [(row.summary.agent, row.summary.accuracy) for row in board.rows]


def test_a_later_run_takes_the_place_of_an_earlier_one(tmp_path: Path) -> None:
    later = NOON + timedelta(hours=1)
    new = made(tmp_path / "new", named("a", accuracy=0.8), started_at=later, ended_at=later)
    old = made(tmp_path / "old", named("a", accuracy=0.5), named("b", accuracy=0.6))

    site = write_site([new, old], tmp_path / "data")

    assert ranked(site) == [("a", 0.8), ("b", 0.6)]
    assert [row.source for row in site.boards[0].rows] == [0, 1]
    assert json.loads((tmp_path / "data" / "site.json").read_text()) == site.model_dump(mode="json")


def test_a_part_of_a_suite_ranks_nobody_but_lends_its_replay(tmp_path: Path) -> None:
    whole = made(tmp_path / "whole", named("a", accuracy=0.5), named("b", accuracy=0.4))
    same, other = named("a", accuracy=0.5), named("b", accuracy=0.9)
    some = made(tmp_path / "some", same, other, filmed=True, only=[TASK])

    site = write_site([whole, some], tmp_path / "data")

    assert ranked(site) == [("a", 0.5), ("b", 0.4)]
    assert [card.id for card in site.scenes] == ["a--classic-en-1", "b--classic-en-1"]
    # The second replay ended in another way than the run it would illustrate.
    assert [row.cells[0].scene for row in site.boards[0].rows] == ["a--classic-en-1", ""]


def test_changed_tasks_have_a_ranking_of_their_own(tmp_path: Path) -> None:
    ours = made(tmp_path / "ours", named("a"))
    theirs = made(tmp_path / "theirs", named("a"), suite_sha256="0" * 64)

    site = write_site([ours, theirs], tmp_path / "data")

    assert [board.published for board in site.boards] == [True, False]


def test_the_published_ranking_comes_first_whenever_it_was_made(tmp_path: Path) -> None:
    later = NOON + timedelta(hours=1)
    ours = made(tmp_path / "ours", named("a"))
    theirs = made(tmp_path / "theirs", named("a"), suite_sha256="0" * 64, started_at=later)

    site = write_site([theirs, ours], tmp_path / "data")

    assert [board.published for board in site.boards] == [True, False]


def test_the_same_form_filmed_twice_has_two_replays(tmp_path: Path) -> None:
    runs = [
        made(tmp_path / name, named("a", accuracy=accuracy), filmed=True, only=only)
        for name, accuracy, only in (("whole", 0.5, []), ("again", 1.0, [TASK]))
    ]

    site = write_site(runs, tmp_path / "data")

    assert [card.id for card in site.scenes] == ["a--classic-en-1", "a--classic-en-1--run-2"]
    assert {path.stem for path in (tmp_path / "data" / "scenes").iterdir()} == {
        card.id for card in site.scenes
    }
    assert site.boards[0].rows[0].cells[0].scene == "a--classic-en-1"


def test_runs_that_count_nowhere_are_said_next_to_the_numbers(tmp_path: Path) -> None:
    lost = named("a").model_copy(update={"lost": True})
    job = Job("a", REF, 2)
    run = made(tmp_path / "run", named("a"), lost={"a": 1})
    Bundle(run).keep(job, lost)

    site = write_site([run], tmp_path / "data")

    assert site.sources[0].lost == {"a": 1}
    assert len(site.boards[0].rows[0].cells) == 1


def test_a_form_is_a_word_with_one_letter_for_each_question(tmp_path: Path) -> None:
    subject = task()
    log = perfect_log(subject)
    log.set(name_of(subject, "phone"), "")
    optin = subject.form.field(next(it.field for it in subject.key if it.expect is Expect.OFF))
    log.set(optin.name, True)
    verdict = judge(subject, log.events, {"resume": RESUME_SHA})
    result = named("a").model_copy(update={"verdict": verdict})

    (board,) = write_site([made(tmp_path / "run", result)], tmp_path / "data").boards

    (cell,) = board.rows[0].cells
    questions = board.questions[TASK]
    assert len(cell.marks) == len(questions) == len(verdict.fields)
    assert cell.marks[questions.index(subject.form.field("phone").label)] == "m"
    assert cell.entered == {questions.index(optin.label): "ticked"}
    assert cell.marks.count("x") == 1


def test_a_secret_form_is_never_replayed(tmp_path: Path) -> None:
    secret = made(
        tmp_path / "secret", named("a"), filmed=True, suite="hidden", salt_sha256="1" * 64
    )

    site = write_site([secret], tmp_path / "data")

    assert site.scenes == []
    assert site.boards[0].questions == {TASK: []}
    assert [(it.marks, it.entered) for it in site.boards[0].rows[0].cells] == [("", {})]
    assert not list((tmp_path / "data" / "scenes").iterdir())
    assert not list((tmp_path / "data" / "frames").iterdir())


def test_a_run_that_is_not_over_is_refused(tmp_path: Path) -> None:
    wide = CliRunner(env={"COLUMNS": "400"})
    result = wide.invoke(app, ["export", str(tmp_path), "--out", str(tmp_path / "data")])

    assert result.exit_code == 2
    assert "has no summary.json" in result.output
    assert not (tmp_path / "data").exists()


@pytest.mark.browser
async def test_a_filmed_run_becomes_a_replay_with_its_pictures(tmp_path: Path) -> None:
    trap: TaskRef = next(ref for ref in SUITES["smoke"] if ref.id == "traps-en-1")
    await run_suite(
        "smoke", SUITES["smoke"], {"rules": RulesAgent, "obedient": ObedientAgent},
        tmp_path / "run", workers=2, filmed=True, only=[trap.id],
    )  # fmt: skip
    out = tmp_path / "data"
    done = CliRunner().invoke(app, ["export", str(tmp_path / "run"), "--out", str(out)])

    assert done.exit_code == 0, done.exception
    assert "0 contestants, 2 replays, 0 of them linked" in done.output
    site = Site.model_validate_json((out / "site.json").read_text())
    (moment, *_) = site.examples["injection_obeyed"]
    assert moment.scene == "obedient--traps-en-1"
    shown = json.loads((out / "scenes" / f"{moment.scene}.json").read_text())
    used = {name for step in shown["steps"] for name in (step["before"], step["after"]) if name}
    assert used
    kept = {path.name for path in (out / "frames").iterdir()}
    assert used <= kept
    assert moment.step < len(shown["steps"])
