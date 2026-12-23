"""Reads a page as a list of questions. One question can be made of several controls."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import NamedTuple

from applybench.agents.view import Control, Item, Text, View

_DIAL_CODE = re.compile(r"\+(\d{1,4})\)?$")
_NUMBERED = re.compile(r"\d+$")
MONTHS = 12


class Shape(StrEnum):
    TEXT = "text"
    NUMBER = "number"
    DATE = "date"
    MONTH = "month and year"
    PHONE = "phone number"
    LIST = "list"
    CHOICE = "choice"
    SEARCH = "search box"
    TICK = "checkbox"
    FILE = "file"


_SHAPES = {
    "text field": Shape.TEXT,
    "long text field": Shape.TEXT,
    "number field": Shape.NUMBER,
    "date field": Shape.DATE,
    "list": Shape.LIST,
    "checkbox": Shape.TICK,
    "file field": Shape.FILE,
}


class Key(NamedTuple):
    """Finds a question again after the page has changed."""

    section: str
    block: str
    label: str
    shape: Shape


@dataclass(frozen=True)
class Question:
    key: Key
    controls: tuple[Control, ...]
    # Of a list or a row of buttons, or what a search box shows right now.
    options: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        return self.key.label

    @property
    def shape(self) -> Shape:
        return self.key.shape

    def answer(self) -> str:
        """What the form holds now, written the way a decision is written."""
        first, *more = self.controls
        match self.shape:
            case Shape.CHOICE:
                return next((control.name for control in self.controls if control.on), "")
            case Shape.TICK:
                return "yes" if first.on else ""
            case Shape.MONTH:
                if first.value not in first.options:
                    return more[0].value
                return f"{more[0].value}-{first.options.index(first.value) + 1:02}"
            case Shape.PHONE:
                return f"{first.value} {more[0].value}" if more[0].value else ""
            case _:
                return first.value

    def holds(self, wanted: str) -> bool:
        if self.shape is Shape.PHONE:
            # Forms group the digits as they like.
            return re.sub(r"\W", "", self.answer()) == re.sub(r"\W", "", wanted)
        return self.answer() == wanted

    def control(self, name: str) -> Control:
        return next(control for control in self.controls if control.name == name)


class Action(NamedTuple):
    """A button or a link that belongs to no question."""

    control: Control
    section: str


@dataclass(frozen=True)
class Page:
    address: str
    title: str
    questions: tuple[Question, ...]
    # Apart, because the name of such a field changes with the file it holds.
    files: tuple[Question, ...]
    actions: tuple[Action, ...]

    def blocks(self, section: str) -> list[str]:
        """The repeated blocks of a section, such as one for each job."""
        keys = [question.key for question in self.questions if question.key.section == section]
        return list(dict.fromkeys(key.block for key in keys if key.block))


def dial_code(option: str) -> str:
    """The country code at the end of an entry such as "Poland (+48)"."""
    found = _DIAL_CODE.search(option)
    return found[1] if found else ""


def read(view: View) -> Page:
    titles = [item.text for item in view.items if isinstance(item, Text) and item.level == 1]
    questions: list[Question] = []
    actions: list[Action] = []
    for section, found in _in_order(view.items):
        if isinstance(found, Question):
            questions.append(found)
        else:
            actions.append(Action(found, section))
    title = titles[0] if titles else ""
    files = tuple(question for question in questions if question.shape is Shape.FILE)
    others = tuple(question for question in questions if question.shape is not Shape.FILE)
    return Page(view.address, title, others, files, tuple(actions))


def _in_order(items: Sequence[Item]) -> Iterator[tuple[str, Question | Control]]:
    groups: dict[tuple[str, ...], list[Control]] = defaultdict(list)
    for item in items:
        if isinstance(item, Control):
            groups[item.inside].append(item)
    section, used = "", set[int]()
    for at, item in enumerate(items):
        if isinstance(item, Text):
            section = item.text if item.level else section
            continue
        if item.number in used:
            continue
        question = _of_group(section, groups[item.inside]) if item.inside else None
        question = question or _of_control(section, item, items[at + 1 :])
        if question is None:
            if item.kind in ("button", "link"):
                yield section, item
            continue
        used |= {control.number for control in question.controls}
        if not item.disabled:
            yield section, question


def _of_group(section: str, group: Sequence[Control]) -> Question | None:
    """A row of radio buttons or buttons, or a list of months next to a year."""
    *around, label = group[0].inside
    kinds = {control.kind for control in group}
    if len(group) > 1 and kinds in ({"radio button"}, {"button"}):
        names = tuple(control.name for control in group)
        return Question(_key(section, around, label, Shape.CHOICE), tuple(group), names)
    if [len(control.options) for control in group] == [MONTHS, 0]:
        return Question(_key(section, around, label, Shape.MONTH), tuple(group))
    return None


def _of_control(section: str, item: Control, after: Sequence[Item]) -> Question | None:
    follows = after[0] if after else None
    has_codes = item.options and all(map(dial_code, item.options))
    if has_codes and isinstance(follows, Control) and follows.kind == "text field":
        key = _key(section, item.inside, follows.name, Shape.PHONE)
        return Question(key, (item, follows), item.options)
    # Without a label nobody can say what belongs there.
    if not item.name:
        return None
    if item.kind == "search box":
        shown: list[Control] = []
        for option in after:
            if not isinstance(option, Control) or option.kind != "option":
                break
            shown.append(option)
        key = _key(section, item.inside, item.name, Shape.SEARCH)
        return Question(key, (item, *shown), tuple(option.name for option in shown))
    if shape := _SHAPES.get(item.kind):
        return Question(_key(section, item.inside, item.name, shape), (item,), item.options)
    return None


def _key(section: str, around: Sequence[str], label: str, shape: Shape) -> Key:
    """Blocks that repeat are numbered. Any other group only narrows down the section."""
    block = next((name for name in around if _NUMBERED.search(name)), "")
    return Key(section, block, label, shape)
