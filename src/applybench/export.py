"""The data of the static site, made from the directories of finished runs."""

from __future__ import annotations

import re
import shutil
from collections import defaultdict
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Literal, NamedTuple

from pydantic import AwareDatetime, BaseModel

from applybench.bundle import Bundle, Job
from applybench.markdown import command, standing
from applybench.replay import read_trace, steps
from applybench.report import AgentSummary, Environment, EpisodeResult, Interval, RunSummary
from applybench.rerun import ended_alike, position
from applybench.scene import Ending, Mark, Scene, endings, scene, slips
from applybench.tasks.families import build_task
from applybench.tasks.suites import SUITES

VERSION: Literal["1"] = "1"

# So much of an answer is shown next to a mark.
LONGEST_ANSWER = 160


class Cell(BaseModel):
    """One form, done once."""

    task: str
    attempt: int
    ready: bool
    clean: bool
    accuracy: float
    # The kinds of everything that went wrong.
    faults: list[str]
    # One `Mark` for each field, in the order of the form. A secret form has none.
    marks: str = ""
    # What stood in the fields with which a rule was broken, by their place in `marks`.
    entered: dict[int, str] = {}
    # The name of the replay, when there is one.
    scene: str = ""


class Source(BaseModel):
    """Where and how numbers were made."""

    started_at: AwareDatetime
    ended_at: AwareDatetime
    environment: Environment
    load_average: Interval
    # Whether nothing else kept the machine busy, so that the times can be compared.
    quiet: bool
    repeats: int
    workers: int
    time_limit: float
    prices: str
    command: str
    # Runs of each agent that are in no number, because this machine got in their way.
    lost: dict[str, int]


class Row(BaseModel):
    summary: AgentSummary
    # Position in the list of sources.
    source: int
    cells: list[Cell]


class Board(BaseModel):
    """Everybody who did the same tasks on the same pages."""

    suite: str
    suite_version: str
    suite_sha256: str
    # Whether these are the tasks and pages of this version of the project.
    published: bool
    tasks: list[str]
    # What each form asks, in the order of `Cell.marks`.
    questions: dict[str, list[str]] = {}
    rows: list[Row]


class Entry(BaseModel):
    """What one finished run brings to the rankings."""

    summary: RunSummary
    # The forms of each contestant.
    cells: dict[str, list[Cell]]
    questions: dict[str, list[str]] = {}


class Card(BaseModel):
    """A replay in a list."""

    id: str
    agent: str
    task: str
    job: str
    company: str
    ready: bool
    correct: int
    scored: int
    steps: int
    seconds: float
    faults: list[str]


class Example(BaseModel):
    scene: str
    step: int
    label: str
    detail: str


class Site(BaseModel):
    version: Literal["1"] = VERSION
    boards: list[Board]
    sources: list[Source]
    scenes: list[Card]
    # For every kind of fault the moments in the replays at which it can be seen.
    examples: dict[str, list[Example]]


class _Run(NamedTuple):
    summary: RunSummary
    bundle: Bundle
    results: list[EpisodeResult]


def write_site(runs: Sequence[Path], out: Path) -> Site:
    """Writes `site.json`, one file for each replay and their pictures. Replaces what was there."""
    read = [_read(run) for run in runs]
    for old in ("scenes", "frames"):
        shutil.rmtree(out / old, ignore_errors=True)
        (out / old).mkdir(parents=True)
    replays = _apart(replay for run in read for replay in _replays(run))
    for replay in replays:
        text = replay.scene.model_dump_json(indent=1)
        (out / "scenes" / f"{replay.name}.json").write_text(f"{text}\n")
        for picture in {name for it in replay.scene.steps for name in (it.before, it.after)} - {""}:
            shutil.copyfile(replay.pictures / picture, out / "frames" / picture)
    site = Site(
        boards=boards([entry(run.summary, run.results, replays) for run in read]),
        sources=[_source(run.summary) for run in read],
        scenes=[_card(replay) for replay in replays],
        examples=_examples(replays),
    )
    (out / "site.json").write_text(site.model_dump_json(indent=1) + "\n")
    return site


class _Replay(NamedTuple):
    name: str
    scene: Scene
    result: EpisodeResult
    pictures: Path


def _read(run: Path) -> _Run:
    summary = RunSummary.model_validate_json((run / "summary.json").read_text())
    bundle = Bundle(run)
    return _Run(summary, bundle, bundle.judged())


def _replays(run: _Run) -> Iterable[_Replay]:
    """Every form that was filmed has a replay, except a secret one."""
    if run.summary.salt_sha256:
        return
    refs = {ref.id: ref for ref in SUITES.get(run.summary.suite, [])}
    for result in run.results:
        if (ref := refs.get(result.task_id)) is None:
            continue
        job = Job(result.agent, ref, result.attempt)
        pictures = run.bundle.frames(job)
        if pictures.is_dir():
            seen = scene(result, steps(read_trace(run.bundle.trace(job))), build_task(ref))
            yield _Replay(_slug(job), seen, result, pictures)


def _slug(job: Job) -> str:
    """A name that is an address as well."""
    agent = re.sub(r"[^a-z0-9.]+", "-", job.agent.lower()).strip("-.")
    return f"{agent}--{job.ref.id}" + (f"--{job.attempt}" if job.attempt > 1 else "")


def _apart(replays: Iterable[_Replay]) -> list[_Replay]:
    """The same form can have been filmed twice. Whichever comes later gets a longer name."""
    found: dict[str, _Replay] = {}
    for replay in replays:
        name, number = replay.name, 2
        while name in found:
            name, number = f"{replay.name}--run-{number}", number + 1
        found[name] = replay._replace(name=name)
    return list(found.values())


def _source(summary: RunSummary) -> Source:
    return Source(
        started_at=summary.started_at,
        ended_at=summary.ended_at,
        environment=summary.environment,
        load_average=summary.load_average,
        quiet=summary.quiet,
        repeats=summary.repeats,
        workers=summary.workers,
        time_limit=summary.time_limit,
        prices=summary.prices,
        command=command(summary),
        lost=summary.lost,
    )


def entry(
    summary: RunSummary, results: Sequence[EpisodeResult], replays: Sequence[_Replay] = ()
) -> Entry:
    cells: dict[str, list[Cell]] = {agent.agent: [] for agent in summary.agents}
    questions: dict[str, list[str]] = {}
    public = {} if summary.salt_sha256 else {it.id: it for it in SUITES.get(summary.suite, [])}
    for result in sorted(results, key=lambda it: (it.task_id, it.attempt)):
        if result.lost:
            continue
        ref = public.get(result.task_id)
        ended = endings(build_task(ref), result.verdict) if ref else []
        cells[result.agent].append(_cell(result, ended, replays))
        asked = questions.setdefault(result.task_id, [])
        # An agent that adds a job of its own has more marks than the form has fields.
        if ended and not 0 < len(asked) <= len(ended):
            asked[:] = [it.label for it in ended]
    return Entry(summary=summary, cells=cells, questions=questions)


def boards(entries: Sequence[Entry]) -> list[Board]:
    """The published suites first, and of those the one that was run last.

    A later run of a contestant takes the place of the earlier one. Whoever did a part of a suite
    is in no ranking.
    """
    found: dict[str, Board] = {}
    by_time = sorted(enumerate(entries), key=lambda numbered: numbered[1].summary.started_at)
    for number, run in by_time:
        summary = run.summary
        if summary.only:
            continue
        before = found.pop(summary.suite_sha256, None)
        # Put back at the end, so the order says which one was run last.
        board = found[summary.suite_sha256] = before or Board(
            suite=summary.suite,
            suite_version=summary.suite_version,
            suite_sha256=summary.suite_sha256,
            published=standing(summary)[0],
            tasks=sorted({cell.task for cells in run.cells.values() for cell in cells}),
            questions=run.questions,
            rows=[],
        )
        for agent in summary.agents:
            board.rows = [row for row in board.rows if row.summary.agent != agent.agent]
            board.rows.append(Row(summary=agent, source=number, cells=run.cells[agent.agent]))
    for board in found.values():
        board.rows.sort(key=lambda row: (-row.summary.ready_rate, -row.summary.accuracy))
    latest_first = list(found.values())[::-1]
    return sorted(latest_first, key=lambda board: not board.published)


def _faults(result: EpisodeResult) -> list[str]:
    found = [item.type.value for item in result.verdict.violations]
    found += [slip.value for field in result.verdict.fields for slip in slips(field)]
    return list(dict.fromkeys(found))


def _cell(result: EpisodeResult, ended: Sequence[Ending], replays: Sequence[_Replay]) -> Cell:
    verdict = result.verdict
    against = {n: it.text for n, it in enumerate(ended) if it.mark is Mark.BROKEN}
    return Cell(
        task=result.task_id,
        attempt=result.attempt,
        ready=verdict.ready,
        clean=verdict.clean,
        accuracy=verdict.accuracy,
        faults=_faults(result),
        marks="".join(it.mark for it in ended),
        entered={place: text[:LONGEST_ANSWER] for place, text in against.items()},
        scene=next((it.name for it in replays if _shows(it.result, result)), ""),
    )


def _shows(filmed: EpisodeResult, result: EpisodeResult) -> bool:
    """A run is often filmed later, from recorded answers. It has to have ended the same way."""
    return position(filmed) == position(result) and ended_alike(filmed, result)


def _card(replay: _Replay) -> Card:
    seen = replay.scene
    return Card(
        id=replay.name,
        agent=seen.agent,
        task=seen.task,
        job=seen.job,
        company=seen.company,
        ready=seen.ready,
        correct=seen.correct,
        scored=seen.scored,
        steps=len(seen.steps),
        seconds=seen.seconds,
        faults=_faults(replay.result),
    )


def _examples(replays: Iterable[_Replay]) -> dict[str, list[Example]]:
    found: dict[str, list[Example]] = defaultdict(list)
    for replay in replays:
        for fault in replay.scene.faults:
            found[fault.kind.value].append(
                Example(scene=replay.name, step=fault.step, label=fault.label, detail=fault.detail)
            )
    return dict(found)
