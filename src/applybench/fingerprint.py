"""Hashes of everything a suite consists of, so that two results can be compared or told apart."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from importlib.resources import files
from pathlib import Path

from pydantic import BaseModel

from applybench.tasks.brief import make_brief
from applybench.tasks.families import build_task
from applybench.tasks.model import SUITE_VERSION, TaskRef
from applybench.tasks.suites import SUITES

LOCK = "suites.lock.json"
_PAGES = ("templates", "static")


class Lock(BaseModel):
    """What the suites of one version are made of: page sources and tasks, each with its hash."""

    version: str
    pages: dict[str, str]
    tasks: dict[str, str]

    def suite(self, refs: Iterable[TaskRef]) -> str:
        parts = {"pages": self.pages, "tasks": {ref.id: self.tasks[ref.id] for ref in refs}}
        return _sha256(json.dumps(parts, sort_keys=True).encode())


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _task(ref: TaskRef) -> str:
    """Covers the form, the answer key and every word the agent is given."""
    task = build_task(ref)
    # Without defaults, or a new optional field in the model would change every task.
    form = task.model_dump_json(exclude_defaults=True)
    return _sha256(f"{form}\n{make_brief(task, start_url='').model_dump_json()}".encode())


def measure(refs: Iterable[TaskRef]) -> Lock:
    arena = files("applybench") / "arena"
    pages = {
        f"{folder}/{source.name}": _sha256(source.read_bytes())
        for folder in _PAGES
        for source in sorted((arena / folder).iterdir(), key=lambda item: item.name)
    }
    return Lock(version=SUITE_VERSION, pages=pages, tasks={ref.id: _task(ref) for ref in refs})


def published() -> Lock:
    return Lock.model_validate_json((files("applybench") / LOCK).read_text())


def everything() -> Lock:
    return measure(ref for refs in SUITES.values() for ref in refs)


if __name__ == "__main__":
    target = Path(__file__).with_name(LOCK)
    target.write_text(everything().model_dump_json(indent=2) + "\n")
