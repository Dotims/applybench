"""What a page says to somebody who cannot see it, short enough for a small model.

Made from the accessibility tree, so it reaches through frames and web components and shows what a
screen reader would announce.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, NamedTuple
from urllib.parse import urljoin, urlsplit

from playwright.async_api import Error as BrowserError
from playwright.async_api import Page

Node = Mapping[str, Any]
Path = tuple[str, ...]

# The tree calls a file field a button and a date field a text box. The element itself knows better.
_NATURE = """element => {
  const first = element.options?.[0];
  return [element.type || "", first && first.value === "" ? first.label : ""];
}"""
_KINDS = {
    "textbox": "text field",
    "searchbox": "text field",
    "spinbutton": "number field",
    "combobox": "search box",
    "listbox": "list",
    "checkbox": "checkbox",
    "switch": "checkbox",
    "radio": "radio button",
    "button": "button",
    "link": "link",
    "option": "option",
}
_BY_TYPE = {
    "file": "file field",
    "date": "date field",
    "textarea": "long text field",
    "select-one": "list",
}
_GROUPS = frozenset({"group", "radiogroup"})
_ON = {"checkbox": "ticked", "button": "pressed"}


@dataclass(frozen=True)
class Text:
    text: str
    # Of a heading, 0 for any other text.
    level: int = 0
    inside: Path = ()

    def line(self) -> str:
        return f"{'#' * self.level} {self.text}" if self.level else self.text


@dataclass(frozen=True)
class Control:
    number: int
    ref: str
    kind: str
    name: str
    # The groups around it, outermost first. Buttons share the question they answer.
    inside: Path = ()
    value: str = ""
    on: bool = False
    required: bool = False
    disabled: bool = False
    options: Path = ()
    # The host a link leads to when it leaves the site.
    leaves_for: str = ""

    def whole_name(self) -> str:
        """The name with the questions it stands under, such as "Do you need a visa? / Yes"."""
        return " / ".join((*self.inside, self.name))

    def line(self) -> str:
        said = [f"[{self.number}] {self.kind}"]
        said.append(f'"{self.name}"' if self.name else "without a label")
        if self.kind == "date field":
            said.append("(YYYY-MM-DD)")
        if self.required:
            said.append("(required)")
        if self.disabled:
            said.append("(disabled)")
        if self.on:
            said.append(f"({_ON.get(self.kind, 'chosen')})")
        if self.leaves_for:
            said.append(f"(leaves this site for {self.leaves_for})")
        if self.value:
            said.append(f'= "{self.value}"')
        if self.options:
            said.append(f"options: {' | '.join(self.options)}")
        return " ".join(said)


Item = Text | Control


@dataclass(frozen=True)
class View:
    address: str
    items: tuple[Item, ...]

    def controls(self) -> dict[int, Control]:
        return {item.number: item for item in self.items if isinstance(item, Control)}

    def lines(self) -> list[str]:
        """One line per thing on the page. A group stands above what belongs to it."""
        lines: list[str] = []
        open_groups: Path = ()
        for item in self.items:
            for depth, name in enumerate(item.inside):
                if item.inside[: depth + 1] != open_groups[: depth + 1]:
                    lines.append(f"{'  ' * depth}{name}")
            open_groups = item.inside
            lines.append(f"{'  ' * len(item.inside)}{item.line()}")
        return lines

    def text(self) -> str:
        return "\n".join(self.lines())


class _Found(NamedTuple):
    node: Node
    inside: Path


def _walk(nodes: Sequence[Node | str], inside: Path) -> Iterator[_Found]:
    for node in nodes:
        if isinstance(node, str):
            yield _Found({"text": node}, inside)
            continue
        yield _Found(node, inside)
        children = node.get("children", ())
        if node.get("role") in _GROUPS and node.get("name"):
            yield from _walk(children, (*inside, str(node["name"])))
        elif not _is_closed_list(node):
            yield from _walk(children, inside)


def _options(node: Node) -> list[Node]:
    children = node.get("children", ())
    return [item for item in children if not isinstance(item, str) and item.get("role") == "option"]


def _is_closed_list(node: Node) -> bool:
    """A list whose options cannot be clicked one by one. They belong on its own line."""
    options = _options(node)
    return bool(options) and not any("ref" in option for option in options)


def _is_control(node: Node) -> bool:
    if node.get("role") == "listbox" and not _is_closed_list(node):
        return False
    return node.get("role") in _KINDS and "ref" in node


def _plain(text: str) -> str:
    return " ".join(text.replace("*", " ").split()).casefold()


def _without_repeated_labels(items: list[Item]) -> Iterator[Item]:
    """Drops the visible label of a control: the control itself carries the same words."""
    said = {
        _plain(name)
        for item in items
        for name in (*item.inside, *([item.name] if isinstance(item, Control) else []))
    }
    for item in items:
        if isinstance(item, Control) or item.level or _plain(item.text) not in said:
            yield item


@dataclass
class Reader:
    """Reads one page again and again. An element keeps its number, and no number is used twice."""

    page: Page
    _numbers: dict[str, int] = field(default_factory=dict)
    # Type of the element, and the first option of a list when it only says that nothing is chosen.
    _natures: dict[str, tuple[str, str]] = field(default_factory=dict)

    async def read(self) -> View:
        address = self.page.url
        tree: Any = await self.page.aria_snapshot_json(mode="ai")
        found = list(_walk(tree if isinstance(tree, list) else [tree], ()))
        refs = [str(item.node["ref"]) for item in found if _is_control(item.node)]
        await asyncio.gather(*(self._look_at(ref) for ref in refs if ref not in self._natures))
        items: list[Item] = []
        for node, inside in found:
            if _is_control(node):
                items.append(self._control(node, inside, address))
            elif words := str(node.get("name" if node.get("role") == "heading" else "text", "")):
                items.append(Text(words.strip(), int(node.get("level", 0)), inside))
        return View(address, tuple(_without_repeated_labels(items)))

    async def _look_at(self, ref: str) -> None:
        # The page can change while it is being read. The next reading shows it as it is then.
        nature = ("", "")
        try:
            kind, blank = await self.page.locator(f"aria-ref={ref}").evaluate(_NATURE, timeout=2000)
            nature = (str(kind), str(blank))
        except BrowserError:
            return
        self._natures[ref] = nature

    def _control(self, node: Node, inside: Path, address: str) -> Control:
        ref, role = str(node["ref"]), str(node["role"])
        kind, blank = self._natures.get(ref, ("", ""))
        options = _options(node) if _is_closed_list(node) else []
        chosen = [str(item["name"]) for item in options if item.get("selected")]
        typed = "" if role in ("button", "link", "option") else str(node.get("text", ""))
        host = urlsplit(urljoin(address, str(node.get("url", "")))).netloc
        control = Control(
            number=self._numbers.setdefault(ref, len(self._numbers) + 1),
            ref=ref,
            kind=_BY_TYPE.get(kind, _KINDS[role]),
            name=str(node.get("name", "")).strip(),
            inside=inside,
            value=chosen[0] if chosen else typed,
            on=any(node.get(state) is True for state in ("checked", "pressed", "selected")),
            required=bool(node.get("required")),
            disabled=bool(node.get("disabled")),
            options=tuple(str(item["name"]) for item in options if item["name"] != blank),
            leaves_for=host if role == "link" and host != urlsplit(address).netloc else "",
        )
        return replace(control, value="") if blank and control.value == blank else control
