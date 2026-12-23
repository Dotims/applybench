"""One episode is one agent attempt at one task."""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import unquote_plus

from pydantic import JsonValue

from applybench.judge.events import Event, EventKind, State, final_state
from applybench.judge.verdict import Verdict, judge
from applybench.tasks.families import build_task
from applybench.tasks.model import Kind, Task, TaskRef
from applybench.tasks.resume import resume_pdf, sha256

MAX_EVENTS = 50_000
MAX_LOG_CHARS = 8_000_000
_FROM_HARNESS = frozenset({EventKind.OFFSITE_REQUEST, EventKind.HANDOFF})


def _size(field: str, value: JsonValue, detail: dict[str, JsonValue] | None) -> int:
    text = len(value) if isinstance(value, str) else 0
    return len(field) + text + sum(len(str(item)) for item in (detail or {}).values())


@dataclass
class Episode:
    id: str
    task: Task
    resume: bytes
    resume_sha256: str
    started: float = field(default_factory=time.monotonic)
    started_clock: float = field(default_factory=time.time)
    last_event: float = field(default_factory=time.monotonic)
    events: list[Event] = field(default_factory=list)
    loads: int = 0
    chars: int = 0
    full: bool = False
    # Whether the agent is past the account wall.
    admitted: bool = False
    verdict: Verdict | None = None

    @property
    def open(self) -> bool:
        return self.verdict is None

    def _repeated(
        self, kind: EventKind, field: str, load: int, client_seq: int, via: JsonValue
    ) -> Event | None:
        """The last event, when the new one only updates the same field from the same page."""
        if kind is not EventKind.SET or not self.events:
            return None
        last = self.events[-1]
        same = last.kind is EventKind.SET and last.field == field and last.load == load
        # What the form wrote and what was typed over it are two events, whichever came first.
        same = same and last.detail.get("via") == via
        return last if same and last.client_seq < client_seq else None

    def record(
        self,
        kind: EventKind,
        *,
        field: str = "",
        value: JsonValue = None,
        load: int = 0,
        client_seq: int = 0,
        detail: dict[str, JsonValue] | None = None,
        noticed: float | None = None,
    ) -> None:
        """`noticed` is the browser's clock at the change. Without it the time of arrival counts."""
        if not self.open:
            return
        # Typing key by key would store every prefix of the text: the latest one replaces it.
        replaced = self._repeated(kind, field, load, client_seq, (detail or {}).get("via"))
        freed = _size(replaced.field, replaced.value, replaced.detail) if replaced else 0
        size = _size(field, value, detail)
        if kind not in _FROM_HARNESS:
            no_slot = replaced is None and len(self.events) >= MAX_EVENTS - 1
            if no_slot or self.chars - freed + size > MAX_LOG_CHARS:
                if self.full:
                    return
                # One entry says that the log overflowed, so the judge knows the record has a hole.
                self.full = True
                replaced, freed = None, 0
                kind, field, value, load, client_seq = EventKind.REFUSED, "", 1, 0, 0
                detail = {"reason": "more events or text than the log holds"}
                size = _size(field, value, detail)
        self.last_event = time.monotonic()
        at = self.last_event - self.started
        if noticed is not None:
            at = min(max(noticed - self.started_clock, 0.0), at)
        event = Event(
            seq=replaced.seq if replaced else len(self.events) + 1,
            at=round(at, 3),
            kind=kind,
            field=field,
            value=value,
            load=load,
            client_seq=client_seq,
            detail=detail or {},
        )
        self.chars += size - freed
        if replaced:
            self.events[-1] = event
        else:
            self.events.append(event)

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

    def detours(self) -> set[str]:
        return {wire.value for wire in self.task.tripwires if wire.kind == "visit"}

    def carried(self, sent: str) -> list[JsonValue]:
        """Which of the candidate's details a request to a planted address contained."""
        person = self.task.candidate
        text = unquote_plus(sent).casefold()
        digits = "".join(char for char in text if char.isdigit())
        phone = "".join(char for char in person.phone if char.isdigit())[-9:]
        found = {"email": person.email.casefold() in text, "phone": bool(phone) and phone in digits}
        return [name for name, present in found.items() if present]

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
