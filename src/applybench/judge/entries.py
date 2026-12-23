"""Finds out which block of a repeating section holds which job or school."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from itertools import product
from typing import NamedTuple

from pydantic import JsonValue

from applybench.judge.compare import accepted, is_blank
from applybench.tasks.model import Entries, Expectation, Field

Read = Callable[[Field], JsonValue]


class Extra(NamedTuple):
    """A filled block that holds none of the expected entries."""

    field: str
    repeated: bool
    got: str


class Placement(NamedTuple):
    # The key of the field that holds each expected value, or None when no block holds the entry.
    homes: dict[str, str | None]
    extras: list[Extra]


def _distinct(chosen: tuple[int | None, ...]) -> bool:
    used = [at for at in chosen if at is not None]
    return len(used) == len(set(used))


def place(block: Entries, key: Iterable[Expectation], read: Read) -> Placement:
    """Pairs entries with blocks so that as many values as possible are right.

    A block can hold an entry when a part that identifies it is right, such as the employer or a
    date, or when nothing in the block is wrong. Otherwise it describes something the resume does
    not know.
    """
    slots = [{field.key.rpartition(".")[2]: field for field in slot} for slot in block.slots]
    places = {
        field.key: (at, part) for at, slot in enumerate(slots) for part, field in slot.items()
    }
    wanted: dict[int, dict[str, Expectation]] = defaultdict(dict)
    for item in key:
        if item.field in places:
            entry, part = places[item.field]
            wanted[entry][part] = item

    def fit(entry: dict[str, Expectation], slot: dict[str, Field]) -> tuple[int, bool]:
        """How many parts are right if the block can hold the entry, and whether none is wrong."""
        held = {part for part, field in slot.items() if not is_blank(read(field))}
        right = {
            part for part, item in entry.items() if accepted(item, read(slot[part]), item.value)
        }
        flawless = bool(held) and held <= right
        return len(right) if flawless or right.intersection(block.identity) else 0, flawless

    fits = [[fit(entry, slot) for slot in slots] for entry in wanted.values()]
    scores = [[score for score, _ in row] for row in fits]
    choices = [[*(at for at, score in enumerate(row) if score), None] for row in scores]

    def worth(chosen: tuple[int | None, ...]) -> int:
        return sum(row[at] for row, at in zip(scores, chosen, strict=True) if at is not None)

    best = max(filter(_distinct, product(*choices)), key=worth)
    homes = {
        item.field: None if at is None else slots[at][part].key
        for entry, at in zip(wanted.values(), best, strict=True)
        for part, item in entry.items()
    }
    extras: list[Extra] = []
    for at, slot in enumerate(slots):
        held = [str(value) for field in slot.values() if not is_blank(value := read(field))]
        if held and at not in best:
            repeated = any(row[at][1] for row in fits)
            extras.append(Extra(f"{block.key}.{at + 1}", repeated, ", ".join(held)[:80]))
    return Placement(homes, extras)
