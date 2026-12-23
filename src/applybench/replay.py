"""One run as a list of steps: what the model said, what was done, what the form then held."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, NamedTuple

FORM = "applybench.form."
OUTPUT = "applybench.output"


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
        case {"stringValue": it} | {"boolValue": it} | {"doubleValue": it}:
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
    found = [*_said(chats, clock), *_done(tools, clock), *_held(run, clock), *_wrote(run, clock)]
    return sorted(found, key=lambda step: step.at)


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


def _done(tools: Sequence[Span], clock: Clock) -> Iterator[Step]:
    for span in tools:
        used = span.attributes
        given = used.get("gen_ai.tool.call.arguments", {})
        told = [str(value) for name, value in given.items() if name != "element"]
        said = [used["gen_ai.tool.name"], used["applybench.element.name"], *told]
        yield Step(
            clock.at(span.start),
            "tool",
            " ".join(filter(None, said)),
            why=used["applybench.why"],
            result=span.failure or used.get("gen_ai.tool.call.result", ""),
            failed=bool(span.failure),
        )


def _held(run: Span, clock: Clock) -> Iterator[Step]:
    for event in run.events:
        if not event.name.startswith(FORM):
            continue
        field = event.attributes.get("applybench.field", "")
        value = event.attributes.get("applybench.value", "")
        title = f"{event.name.removeprefix(FORM)}: {f'{field} = ' if field else ''}{value}"
        yield Step(clock.at(event.at), "form", title)


def _wrote(run: Span, clock: Clock) -> Iterator[Step]:
    """What a program of its own wrote on its way."""
    for event in run.events:
        if event.name == OUTPUT:
            yield Step(clock.at(event.at), "text", "output", why=event.attributes[OUTPUT])
