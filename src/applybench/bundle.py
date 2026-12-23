"""The directory of a run: its plan, one result and one trace for every form, and the summary."""

from __future__ import annotations

import re
import shutil
from collections.abc import Iterable, Iterator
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


class OtherRunError(ValueError):
    """What is in the directory was planned in another way, so the two cannot become one run."""


def _flat(plan: Plan) -> dict[str, JsonValue]:
    environment: dict[str, JsonValue] = plan.environment.model_dump(mode="json")
    return plan.model_dump(mode="json", exclude={"environment"}) | environment


class Bundle:
    def __init__(self, out: Path) -> None:
        self._out = out
        self._plan = out / "plan.json"

    def begin(self, plan: Plan, jobs: Iterable[Job], resume: bool) -> dict[Job, EpisodeResult]:
        """Makes room for the run. When it goes on from before, gives back what is done."""
        if resume and self._plan.exists():
            self._compare(plan)
            return self._finished(jobs)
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

    def _finished(self, jobs: Iterable[Job]) -> dict[Job, EpisodeResult]:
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
        (self._out / "summary.json").write_text(summary.model_dump_json(indent=2))
