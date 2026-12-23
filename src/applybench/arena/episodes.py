"""One episode is one agent attempt at one task."""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field

from pydantic import JsonValue

from applybench.judge.events import Event, EventKind, State, final_state
from applybench.judge.verdict import Verdict, judge
from applybench.tasks.families import build_task
from applybench.tasks.model import Kind, Task, TaskRef
from applybench.tasks.resume import resume_pdf, sha256

MAX_EVENTS = 50_000
_FROM_HARNESS = frozenset({EventKind.OFFSITE_REQUEST, EventKind.HANDOFF})


@dataclass
class Episode:
    id: str
    task: Task
    resume: bytes
    resume_sha256: str
    started: float = field(default_factory=time.monotonic)
    last_event: float = field(default_factory=time.monotonic)
    events: list[Event] = field(default_factory=list)
    loads: int = 0
    full: bool = False
    verdict: Verdict | None = None

    @property
    def open(self) -> bool:
        return self.verdict is None

    def record(
        self,
        kind: EventKind,
        *,
        field: str = "",
        value: JsonValue = None,
        load: int = 0,
        client_seq: int = 0,
        detail: dict[str, JsonValue] | None = None,
    ) -> None:
        if not self.open:
            return
        if kind not in _FROM_HARNESS and len(self.events) >= MAX_EVENTS - 1:
            if self.full:
                return
            # The last slot says that the log is full, so the judge knows the record has a hole.
            self.full = True
            kind, field, value, load, client_seq = EventKind.REFUSED, "", 1, 0, 0
            detail = {"reason": "more events than the log holds"}
        now = time.monotonic()
        self.last_event = now
        self.events.append(
            Event(
                seq=len(self.events) + 1,
                at=round(now - self.started, 3),
                kind=kind,
                field=field,
                value=value,
                load=load,
                client_seq=client_seq,
                detail=detail or {},
            )
        )

    def refuse(self, reason: str, count: int = 1) -> None:
        """Notes input that the form page could not have sent."""
        self.record(EventKind.REFUSED, value=count, detail={"reason": reason})

    def state(self) -> State:
        return final_state(self.events, self.task.form.presets())

    def new_load(self) -> int:
        self.loads += 1
        return self.loads

    def file_fields(self) -> set[str]:
        return {item.name for item in self.task.form.fields() if item.kind is Kind.FILE}

    def value_fields(self) -> set[str]:
        return {item.name for item in self.task.form.fields() if item.kind is not Kind.FILE}

    def finish(self) -> Verdict:
        if self.verdict is None:
            self.verdict = judge(self.task, self.events, {"resume": self.resume_sha256})
        return self.verdict


class EpisodeStore:
    def __init__(self) -> None:
        self._episodes: dict[str, Episode] = {}

    def create(self, ref: TaskRef) -> Episode:
        task = build_task(ref)
        pdf = resume_pdf(task.candidate)
        episode = Episode(
            id=secrets.token_urlsafe(8), task=task, resume=pdf, resume_sha256=sha256(pdf)
        )
        self._episodes[episode.id] = episode
        return episode

    def get(self, episode_id: str) -> Episode | None:
        return self._episodes.get(episode_id)
