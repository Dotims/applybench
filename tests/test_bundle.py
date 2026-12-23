"""The directory of a run, and going on in it after an interruption."""

from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from applybench.agents.noop import NoopAgent
from applybench.bundle import Bundle, Job, OtherRunError
from applybench.gateway.budget import Ledger
from applybench.report import Environment, EpisodeResult, Plan, RunSummary
from applybench.runner import run_suite, unjudged
from applybench.tasks.model import TaskRef

REFS = [TaskRef(family="classic", lang=lang, seed=1) for lang in ("en", "pl")]
JOBS = [Job("ollama/x:2b", ref, 1) for ref in REFS]


def plan(**more: object) -> Plan:
    known = Plan(
        suite="probe", suite_sha256="0" * 64, public_sha256="0" * 64, contestants=["noop"],
        repeats=1, workers=1, time_limit=900, prices="2026-12-23", zloty_per_usd=Decimal(4),
        environment=Environment(
            applybench="0.1.0", python="3.12", playwright="1.66", browser="chromium 161",
            platform="Linux", cpu="Example CPU", cpus=12, memory_gb=31,
        ),
    )  # fmt: skip
    return known.model_copy(update=more)


def result(job: Job, **more: object) -> EpisodeResult:
    noon = datetime(2026, 12, 23, 12, tzinfo=UTC)
    known = EpisodeResult(
        agent=job.agent, task_id=job.ref.id, attempt=1, started_at=noon, ended_at=noon, seconds=1,
        load_average=0.5, verdict=unjudged(job.ref, "x").verdict, events=[],
    )  # fmt: skip
    return known.model_copy(update=more)


def test_a_run_goes_on_with_what_is_done_and_repeats_what_the_machine_spoiled(
    tmp_path: Path,
) -> None:
    done, spoiled = JOBS
    first = Bundle(tmp_path)
    assert first.begin(plan(), JOBS, resume=True) == {}
    first.keep(done, result(done))
    first.keep(spoiled, result(spoiled, lost=True))

    assert Bundle(tmp_path).begin(plan(), JOBS, resume=True) == {done: result(done)}
    assert Bundle(tmp_path).begin(plan(), JOBS, resume=False) == {}
    assert not list((tmp_path / "episodes").iterdir())


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"time_limit": 60}, "time_limit was 900.0 and is 60"),
        ({"contestants": ["noop", "naive"]}, "contestants was"),
        (
            {"environment": plan().environment.model_copy(update={"cpus": 4})},
            "cpus was 12 and is 4",
        ),
    ],
)
def test_two_different_runs_do_not_become_one(
    tmp_path: Path, change: dict[str, object], said: str
) -> None:
    Bundle(tmp_path).begin(plan(), JOBS, resume=False)

    with pytest.raises(OtherRunError, match=said):
        Bundle(tmp_path).begin(plan(**change), JOBS, resume=True)


@pytest.mark.parametrize("resume", [True, False])
def test_a_run_that_begins_takes_the_summary_of_the_one_before_away(
    tmp_path: Path, resume: bool
) -> None:
    before = Bundle(tmp_path)
    before.begin(plan(), JOBS, resume=False)
    (tmp_path / "summary.json").write_text("{}")

    Bundle(tmp_path).begin(plan(), JOBS, resume=resume)

    assert not (tmp_path / "summary.json").exists()


def test_only_a_run_that_goes_on_keeps_what_was_spent(tmp_path: Path) -> None:
    bundle = Bundle(tmp_path)
    bundle.begin(plan(), JOBS, resume=False)
    Ledger(bundle.spending).book(Decimal(3))

    bundle.begin(plan(), JOBS, resume=True)
    assert Ledger(bundle.spending).spent == 3
    bundle.begin(plan(), JOBS, resume=False)
    assert Ledger(bundle.spending).spent == 0


def test_two_runs_never_work_in_one_directory_at_the_same_time(tmp_path: Path) -> None:
    with (
        Bundle(tmp_path).alone(),
        pytest.raises(OtherRunError, match="another run is at work"),
        Bundle(tmp_path).alone(),
    ):
        pass
    with Bundle(tmp_path).alone():
        pass


def test_agents_whose_files_would_have_one_name_do_not_start(tmp_path: Path) -> None:
    alike = [Job(name, REFS[0], 1) for name in ("a@ollama/x:2b", "a@ollama/x-2b")]

    with pytest.raises(OtherRunError, match="would share their files"):
        Bundle(tmp_path).begin(plan(), alike, resume=False)


@pytest.mark.browser
async def test_an_interrupted_suite_ends_with_every_task_in_its_summary(tmp_path: Path) -> None:
    async def sitting(look: Callable[[EpisodeResult], None], resume: bool) -> RunSummary:
        return await run_suite(
            "probe", REFS, {"noop": NoopAgent}, tmp_path, on_result=look, resume=resume
        )

    def pull_the_plug(_: EpisodeResult) -> None:
        raise ConnectionError

    with pytest.raises(ExceptionGroup):
        await sitting(pull_the_plug, resume=False)
    assert not (tmp_path / "summary.json").exists()

    seen: list[EpisodeResult] = []
    summary = await sitting(seen.append, resume=True)

    assert [episode.task_id for episode in seen] == [REFS[1].id]
    assert summary.agents[0].runs == 2
    assert summary.started_at < seen[0].started_at < seen[0].ended_at == summary.ended_at


@pytest.mark.browser
async def test_only_the_tasks_that_were_named_are_run(tmp_path: Path) -> None:
    done: list[str] = []
    summary = await run_suite(
        "probe", REFS, {"noop": NoopAgent}, tmp_path, only=["classic-pl-1"],
        on_result=lambda result: done.append(result.task_id),
    )  # fmt: skip

    assert done == summary.only == ["classic-pl-1"]
