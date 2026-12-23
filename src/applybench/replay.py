"""One run as a list of steps: what the model said, what was done, what the form then held."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal, NamedTuple

FORM = "applybench.form."
OUTPUT = "applybench.output"
# The pictures of a step.
BEFORE = "applybench.frame.before"
AFTER = "applybench.frame.after"
BOX = "applybench.frame.box"
CHANGED = "applybench.frame"
# The page looks at all its fields every 250 ms, so a change can be reported this much later.
LATE = 500_000_000
# What a page reports in one go arrives within this time.
TOGETHER = 100_000_000
_NOTHING = frozenset({"", "false", "null"})
# Recorded when the run is over, so no action is to blame for its time.
_AT_THE_END = frozenset({"handoff", "offsite_request", "refused"})


class Change(NamedTuple):
    """Something the form server recorded."""

    kind: str
    field: str
    value: str
    # What made the page report it: an event, a look at all fields, its loading or the form itself.
    via: str
    # The name of the control. Several fields can have the same label.
    id: str = ""

    def __str__(self) -> str:
        return f"{self.kind}: {f'{self.field} = ' if self.field else ''}{self.value}"


@dataclass(frozen=True)
class Step:
    # Seconds since the run began.
    at: float
    kind: Literal["model", "tool", "form", "text"]
    title: str
    # The reason of an action or the thoughts of a model.
    why: str = ""
    result: str = ""
    failed: bool = False
    # What the run had cost by then.
    usd: float = 0.0
    tokens: int = 0
    # What the form recorded because of this step.
    changes: tuple[Change, ...] = ()
    # Names of pictures: the window before and after the step, and where in it something was done.
    before: str = ""
    after: str = ""
    box: tuple[float, ...] = ()


class SpanEvent(NamedTuple):
    at: int
    name: str
    attributes: dict[str, Any]


class Span(NamedTuple):
    name: str
    start: int
    end: int
    attributes: dict[str, Any]
    events: list[SpanEvent]
    # Why the work failed, or nothing.
    failure: str

    @property
    def operation(self) -> str:
        return str(self.attributes["gen_ai.operation.name"])


def read_trace(path: Path) -> list[Span]:
    """The spans of a file in OTLP JSON lines, in the order in which they began."""
    lines = (json.loads(line) for line in path.read_text().splitlines() if line)
    spans = [
        Span(
            span["name"],
            int(span["startTimeUnixNano"]),
            int(span["endTimeUnixNano"]),
            _attributes(span),
            [
                SpanEvent(int(item["timeUnixNano"]), item["name"], _attributes(item))
                for item in span.get("events", [])
            ],
            str(span.get("status", {}).get("message", "")),
        )
        for line in lines
        for resource in line["resourceSpans"]
        for scope in resource["scopeSpans"]
        for span in scope["spans"]
    ]
    return sorted(spans, key=lambda span: span.start)


def _attributes(holder: Mapping[str, Any]) -> dict[str, Any]:
    return {item["key"]: _value(item["value"]) for item in holder.get("attributes", [])}


def _value(value: Mapping[str, Any]) -> Any:
    """OTLP names the type of every value. A 64-bit number travels as text."""
    match dict(value):
        case {"arrayValue": array}:
            return [_value(item) for item in array.get("values", [])]
        case {"kvlistValue": pairs}:
            return {item["key"]: _value(item["value"]) for item in pairs.get("values", [])}
        case {"intValue": number}:
            return int(number)
        case {"stringValue": text}:
            # A model can send half of an emoji, which nothing after this could write down.
            return text.encode("utf-8", "replace").decode("utf-8")
        case {"boolValue": it} | {"doubleValue": it}:
            return it
    return None


class Clock:
    """Seconds since a run began. A recorded answer counts as long as it once took to come."""

    def __init__(self, start: int, chats: Sequence[Span]) -> None:
        self._start = start
        self._recorded = [
            (span.start, span.attributes["applybench.seconds"])
            for span in chats
            if span.attributes["applybench.replayed"]
        ]

    def at(self, moment: int) -> float:
        waited = sum(seconds for asked, seconds in self._recorded if asked <= moment)
        return round((moment - self._start) / 1e9 + waited, 2)


def steps(spans: Sequence[Span]) -> list[Step]:
    """Everything that happened, in the order of time."""
    run = next(span for span in spans if span.operation == "invoke_agent")
    chats = [span for span in spans if span.operation == "chat"]
    tools = [span for span in spans if span.operation == "execute_tool"]
    clock = Clock(run.start, chats)
    done, alone = _shared_out(tools, _changes(run))
    found = [
        *_said(chats, clock),
        *(_did(span, changes, clock) for span, changes in done),
        *_held(alone, clock),
        *_wrote(run, clock),
    ]
    pictures = [(clock.at(it.at), it.attributes) for it in run.events if it.name == CHANGED]
    return _illustrated(sorted(found, key=lambda step: step.at), pictures)


type Timed = list[tuple[int, Change]]


def _changes(run: Span) -> Timed:
    """What changed in the form. A page that has just been loaded reports all that it holds."""
    found = [
        (
            event.at,
            Change(
                event.name.removeprefix(FORM),
                event.attributes.get("applybench.field", ""),
                event.attributes.get("applybench.value", ""),
                event.attributes.get("applybench.via", ""),
                event.attributes.get("applybench.field_id", ""),
            ),
        )
        for event in run.events
        if event.name.startswith(FORM)
    ]
    changed, held = [], dict[str, str]()
    for at, it in sorted(found, key=lambda timed: timed[0]):
        known = held.get(it.id, "") if it.id else ""
        if it.via != "load" or (it.value != known and it.value not in _NOTHING):
            changed.append((at, it))
        held[it.id] = it.value
    return changed


def _shared_out(
    tools: Sequence[Span], changes: Timed
) -> tuple[list[tuple[Span, tuple[Change, ...]]], Timed]:
    """Gives each change to the action that was going on, and returns those without one."""
    starts = [*(span.start for span in tools[1:]), 1 << 63]
    windows = [
        (span.start, min(span.end + LATE, then)) for span, then in zip(tools, starts, strict=False)
    ]
    shared: list[list[Change]] = [[] for _ in tools]
    alone: Timed = []
    for at, change in changes:
        during = [n for n, (first, last) in enumerate(windows) if first <= at < last]
        if during and change.kind not in _AT_THE_END:
            shared[during[0]].append(change)
        else:
            alone.append((at, change))
    done = [(span, tuple(its)) for span, its in zip(tools, shared, strict=True)]
    return done, alone


def _said(chats: Sequence[Span], clock: Clock) -> Iterator[Step]:
    usd = 0.0
    for span in chats:
        told = span.attributes
        usd += told["applybench.cost.usd"]
        parts = [part for it in told["gen_ai.output.messages"] for part in it.get("parts", [])]
        calls = [f"{it['name']} {it['arguments']}" for it in parts if it["type"] == "tool_call"]
        thoughts = [it["content"] for it in parts if it["type"] == "reasoning"]
        words = [it["content"] for it in parts if it["type"] == "text"]
        yield Step(
            clock.at(span.end),
            "model",
            "; ".join(calls or words),
            why="\n".join([*thoughts, *(words if calls else [])]),
            usd=usd,
            tokens=told["gen_ai.usage.input_tokens"] + told["gen_ai.usage.output_tokens"],
        )


def _did(span: Span, changes: tuple[Change, ...], clock: Clock) -> Step:
    used = span.attributes
    given = used.get("gen_ai.tool.call.arguments", {})
    told = [str(value) for name, value in given.items() if name != "element"]
    said = [used["gen_ai.tool.name"], used["applybench.element.name"], *told]
    return Step(
        clock.at(span.start),
        "tool",
        " ".join(filter(None, said)),
        why=used["applybench.why"],
        result=span.failure or used.get("gen_ai.tool.call.result", ""),
        failed=bool(span.failure),
        changes=changes,
        before=used.get(BEFORE, ""),
        after=used.get(AFTER, ""),
        box=tuple(used.get(BOX, ())),
    )


def _held(alone: Timed, clock: Clock) -> Iterator[Step]:
    """Changes without an action that is known. What was reported in one go is one step."""
    groups: list[Timed] = []
    for at, change in alone:
        if groups and at - groups[-1][-1][0] < TOGETHER:
            groups[-1].append((at, change))
        else:
            groups.append([(at, change)])
    for group in groups:
        first, changes = group[0][0], tuple(change for _, change in group)
        yield Step(clock.at(first), "form", "; ".join(map(str, changes)), changes=changes)


def _illustrated(
    found: Sequence[Step], pictures: Sequence[tuple[float, Mapping[str, Any]]]
) -> list[Step]:
    """A picture shows what the step before it did. An action has pictures of its own."""
    shown = list(found)
    for at, picture in pictures:
        before = sum(step.at <= at for step in found) - 1
        if before >= 0 and shown[before].kind == "form":
            box = tuple(picture.get(BOX, ()))
            shown[before] = replace(shown[before], after=picture[AFTER], box=box)
    return shown


def _wrote(run: Span, clock: Clock) -> Iterator[Step]:
    """What a program of its own wrote on its way."""
    for event in run.events:
        if event.name == OUTPUT:
            yield Step(clock.at(event.at), "text", "output", why=event.attributes[OUTPUT])
