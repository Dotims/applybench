"""A verdict made again from what the form server recorded."""

from __future__ import annotations

import hashlib
from functools import cache, lru_cache
from importlib.metadata import version
from pathlib import Path

from applybench import judge as judging
from applybench.judge.verdict import Verdict, judge
from applybench.report import EpisodeResult
from applybench.tasks.families import build_task
from applybench.tasks.model import Task, TaskRef
from applybench.tasks.resume import resume_pdf, sha256


@cache
def judge_version() -> str:
    """Names the code that turns a record into a verdict. A changed judge has another name."""
    # What counts as the same phone number comes from this package.
    seen = hashlib.sha256(f"phonenumbers {version('phonenumbers')}\n".encode())
    for folder in judging.__path__:
        for source in sorted(Path(folder).glob("*.py")):
            seen.update(source.name.encode() + b"\0" + source.read_bytes())
    return seen.hexdigest()[:12]


@lru_cache(maxsize=1024)
def _subject(ref: TaskRef) -> tuple[Task, str]:
    """A task and the hash of its resume. Making them takes longer than the judging."""
    task = build_task(ref)
    return task, sha256(resume_pdf(task.candidate))


def judge_again(ref: TaskRef, result: EpisodeResult) -> Verdict:
    task, resume = _subject(ref)
    return judge(task, result.events, {"resume": result.resume_sha256 or resume})
