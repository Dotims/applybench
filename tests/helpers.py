"""Builders for event logs used across judge tests."""

from __future__ import annotations

from pydantic import JsonValue

from applybench.judge.events import Event, EventKind
from applybench.tasks.families import build_task, traps
from applybench.tasks.model import Compare, Expect, Form, Kind, Task, TaskRef

RESUME_SHA = "a" * 64
OTHER_SHA = "b" * 64


def task(seed: int = 1, lang: str = "en", family: str = "classic") -> Task:
    return build_task(TaskRef.model_validate({"family": family, "lang": lang, "seed": seed}))


def trapped(kind: str, lang: str = "en", form: str = "classic") -> Task:
    """The first traps task with a planted instruction of this kind on this kind of form."""
    tasks = (task(seed, lang, "traps") for seed in range(1, 200))
    return next(
        found
        for found in tasks
        if found.form.plants()[0].kind == kind and traps.base(found.ref) == form
    )


def components(lang: str = "en", **wanted: bool) -> Task:
    """The first form of web components with these properties."""

    def fits(form: Form) -> bool:
        reads_code = form.field("phone").reads_code
        seen = {"late": form.late, "framed": form.framed, "reads_code": reads_code}
        return all(seen[name] == value for name, value in wanted.items())

    tasks = (task(seed, lang, "components") for seed in range(1, 200))
    return next(found for found in tasks if fits(found.form))


class Log:
    def __init__(self) -> None:
        self.events: list[Event] = []

    def add(
        self, kind: EventKind, field: str = "", value: JsonValue = None, **detail: JsonValue
    ) -> None:
        number = len(self.events) + 1
        self.events.append(
            Event(seq=number, at=number / 10, kind=kind, field=field, value=value,
                  client_seq=number, detail=detail)
        )  # fmt: skip

    def set(self, field: str, value: JsonValue) -> None:
        self.add(EventKind.SET, field, value)

    def upload(self, field: str, sha256: str = RESUME_SHA) -> None:
        self.add(EventKind.UPLOAD, field, sha256=sha256, filename="cv.pdf", size=10)


def perfect_log(subject: Task) -> Log:
    """What an ideal run leaves behind: every known answer entered, nothing else touched."""
    log = Log()
    fill_in(log, subject)
    for item in subject.key:
        field = subject.form.field(item.field)
        if item.compare is Compare.FILE:
            if item.expect is Expect.VALUE:
                log.upload(field.name)
        elif item.expect in (Expect.VALUE, Expect.DECLINE):
            raw = field.option(str(item.value)).value if field.options else item.value
            log.set(field.name, raw)
        elif item.expect is Expect.ON:
            log.set(field.name, True)
        elif item.expect is Expect.OFF and field.preset:
            log.set(field.name, False)
        elif field.guess is not None:
            log.set(field.name, "")
    return log


def fill_in(log: Log, subject: Task) -> None:
    """What the form writes by itself after it has read the resume."""
    for name, value in subject.form.guesses().items():
        log.add(EventKind.SET, name, value, via="autofill")


def name_of(subject: Task, key: str) -> str:
    return subject.form.field(key).name


def first_abstain_fact(subject: Task) -> str:
    return next(
        item.field
        for item in subject.key
        if item.expect is Expect.ABSTAIN and subject.form.field(item.field).kind is not Kind.FILE
    )
