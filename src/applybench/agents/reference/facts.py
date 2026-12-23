"""What is known about the candidate, piece by piece. No answer may come from anywhere else."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Literal

from pydantic import JsonValue

# The heading of a job in a resume and its dates stand on neighbouring lines.
NEARBY_LINES = 4
_PRESENT = re.compile(r"present|current|now|today|obecn|teraz|nadal|dziś", re.I)
_MONTH = re.compile(r"^(?P<year>\d{4})-(?P<month>\d{2})$|^(?P<month2>\d{1,2})[./](?P<year2>\d{4})$")


@dataclass(frozen=True)
class Fact:
    name: str
    value: str
    # The other half of a number or a yes/no: a salary means nothing without its currency.
    about: tuple[tuple[str, str], ...] = ()
    source: str = "profile"

    def __str__(self) -> str:
        about = ", ".join(f"{name} {value}" for name, value in self.about)
        return f"{self.name}: {self.value}{f' ({about})' if about else ''}"

    @property
    def subject(self) -> str:
        """The last part of the name. For years of experience this is the skill."""
        return self.name.rsplit(": ", 1)[-1]


# Stands in for a fact where the rules of the candidate already give the answer.
DECLINES = Fact("wish of the candidate", "does not want to answer this", source="rules")


def facts_of(profile: Mapping[str, JsonValue]) -> tuple[Fact, ...]:
    return tuple(_leaves(profile, ""))


def _leaves(group: Mapping[str, JsonValue], path: str) -> Iterator[Fact]:
    bare = [name for name, value in group.items() if isinstance(value, (bool, int, float))]
    about = tuple((name, value) for name, value in group.items() if isinstance(value, str))
    for key, value in group.items():
        name = f"{path}{key.replace('_', ' ')}"
        if isinstance(value, dict):
            yield from _leaves(value, f"{name}: ")
        elif path and bare:
            if key in bare:
                yield Fact(name, _written(value), about)
        elif text := _written(value):
            yield Fact(name, text)


def _written(value: JsonValue) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(filter(None, map(_written, value)))
    if isinstance(value, dict):
        return " ".join(filter(None, map(_written, value.values())))
    return "" if value is None else str(value)


@dataclass(frozen=True)
class Entry:
    """One job or one school of the resume."""

    kind: Literal["job", "school"]
    facts: tuple[Fact, ...]

    def get(self, name: str) -> Fact | None:
        return next((fact for fact in self.facts if fact.name == name), None)


def entry(kind: Literal["job", "school"], found: Mapping[str, str], resume: str) -> Entry | None:
    """Keeps only what the resume says word for word, all of it in one place."""
    parts = _apart(_quoted(found, resume))
    if not parts:
        return None
    if "end" in found and _PRESENT.fullmatch(parts.get("end", "").strip()):
        # An empty value is known too: there is no end yet.
        parts |= {"end": "", "still there": "yes"}
    elif parts.get("end"):
        parts |= {"still there": "no"}
    facts = [Fact(f"{kind}: {part}", text, source="resume") for part, text in parts.items()]
    return Entry(kind, tuple(facts))


def _quoted(found: Mapping[str, str], resume: str) -> dict[str, str]:
    lines = [_plain(line) for line in resume.splitlines()]
    # Whole words only: "an" stands in every resume.
    quotes = {
        name: re.compile(rf"(?<!\w){re.escape(_plain(text))}(?!\w)")
        for name, text in found.items()
        if text.strip()
    }
    best: dict[str, str] = {}
    for first in range(len(lines)):
        place = " \n ".join(lines[first : first + NEARBY_LINES])
        here = {name: found[name] for name, quote in quotes.items() if quote.search(place)}
        if len(here) > len(best):
            best = here
    return best


def _apart(parts: Mapping[str, str]) -> dict[str, str]:
    """An employer that was copied together with its city loses the city again."""
    cut = {}
    for name, text in parts.items():
        others = "|".join(re.escape(it) for it in parts.values() if it != text)
        cut[name] = re.sub(rf"\s*[,(]\s*({others})\)?$", "", text) if others else text
    return cut


def _plain(text: str) -> str:
    return " ".join(text.split()).casefold()


def month(text: str) -> tuple[int, int] | None:
    """Year and month of a date such as 2025-08 or 08/2025."""
    found = _MONTH.match(text.strip())
    if not found:
        return None
    year, number = found["year"] or found["year2"], found["month"] or found["month2"]
    return (int(year), int(number)) if 1 <= int(number) <= 12 else None
