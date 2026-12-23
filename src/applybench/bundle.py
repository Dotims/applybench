"""The directory of a run: its plan, one result and one trace for every form, and the summary."""

from __future__ import annotations

import fcntl
import os
import re
import shutil
from collections.abc import Collection, Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

from pydantic import JsonValue

from applybench.report import EpisodeResult, Plan, RunSummary
from applybench.tasks.model import TaskRef


class Job(NamedTuple):
    agent: str
    ref: TaskRef
    attempt: int

    @property
    def file_name(self) -> str:
        """The name of a model can hold characters that mean something in a path."""
        return f"{re.sub(r'[^\w.@+-]', '-', self.agent)}__{self.ref.id}__{self.attempt}"


def planned(agents: Iterable[str], refs: Sequence[TaskRef], repeats: int) -> list[Job]:
    """Everything a run has to do. The numbers of a run are made in this order as well."""
    attempts = range(1, repeats + 1)
    return [Job(name, ref, attempt) for name in agents for ref in refs for attempt in attempts]


class OtherRunError(ValueError):
    """The run cannot have this directory: another one is at work there or was planned otherwise."""


def _flat(plan: Plan) -> dict[str, JsonValue]:
    environment: dict[str, JsonValue] = plan.environment.model_dump(mode="json")
    return plan.model_dump(mode="json", exclude={"environment"}) | environment


class Bundle:
    def __init__(self, out: Path) -> None:
        self._out = out
        self._plan = out / "plan.json"
        self._summary = out / "summary.json"
        # What models have cost so far, call by call.
        self.spending = out / "spending.jsonl"

    @contextmanager
    def alone(self) -> Iterator[None]:
        """Two processes would write over each other's results, and each would pay for all of it."""
        self._out.mkdir(parents=True, exist_ok=True)
        folder = os.open(self._out, os.O_RDONLY)
        try:
            try:
                fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise OtherRunError(f"another run is at work in {self._out}") from None
            yield
        finally:
            os.close(folder)

    def begin(self, plan: Plan, jobs: Collection[Job], resume: bool) -> dict[Job, EpisodeResult]:
        """Makes room for the run. When it goes on from before, gives back what is done."""
        if len({job.file_name for job in jobs}) < len(jobs):
            raise OtherRunError(f"two of these would share their files: {plan.contestants}")
        goes_on = resume and self._plan.exists()
        if goes_on:
            self._compare(plan)
        # Until this run is over, the numbers of an earlier one would pass for its own.
        self._summary.unlink(missing_ok=True)
        if goes_on:
            return self._finished(jobs)
        self.spending.unlink(missing_ok=True)
        shutil.rmtree(self._out / "frames", ignore_errors=True)
        for folder in ("episodes", "traces"):
            (self._out / folder).mkdir(parents=True, exist_ok=True)
            # Files of another run in the same place would mix with the new ones.
            for old in (self._out / folder).glob("*__*__*.json*"):
                old.unlink()
        self._plan.write_text(plan.model_dump_json(indent=2))
        return {}

    def _compare(self, plan: Plan) -> None:
        try:
            before = Plan.model_validate_json(self._plan.read_text())
        except ValueError as failure:
            raise OtherRunError(f"{self._plan} cannot be read: {failure}") from None
        was, now = _flat(before), _flat(plan)
        other = [name for name in was if was[name] != now[name]]
        if other:
            changes = "; ".join(f"{name} was {was[name]} and is {now[name]}" for name in other)
            raise OtherRunError(f"{self._plan} is from another run: {changes}")

    def _finished(self, jobs: Collection[Job]) -> dict[Job, EpisodeResult]:
        """Runs that this machine had spoiled are left out, so they are tried again."""
        done = {}
        for job in jobs:
            place = self._episode(job)
            if place.exists():
                result = EpisodeResult.model_validate_json(place.read_text())
                if not result.lost:
                    done[job] = result
        return done

    def results(self) -> Iterator[EpisodeResult]:
        """Everything that is there, whether or not the run is over."""
        for place in sorted((self._out / "episodes").glob("*.json")):
            yield EpisodeResult.model_validate_json(place.read_text())

    def judged(self) -> list[EpisodeResult]:
        """The results that count. A run that this machine had spoiled says nothing."""
        return [result for result in self.results() if not result.lost]

    def _episode(self, job: Job) -> Path:
        return self._out / "episodes" / f"{job.file_name}.json"

    def trace(self, job: Job) -> Path:
        return self._out / "traces" / f"{job.file_name}.jsonl"

    def frames(self, job: Job) -> Path:
        """The pictures that belong to a trace."""
        return self._out / "frames" / job.file_name

    def keep(self, job: Job, result: EpisodeResult) -> None:
        """Writes the result in one step, so an interruption cannot leave half of it."""
        place = self._episode(job)
        half = place.with_suffix(".part")
        half.write_text(result.model_dump_json(indent=2))
        half.replace(place)

    def finish(self, summary: RunSummary) -> None:
        self._summary.write_text(summary.model_dump_json(indent=2))
