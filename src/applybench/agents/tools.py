"""What an agent can do with a browser. Each action answers with what it changed on the page."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import date
from difflib import SequenceMatcher
from typing import NamedTuple

from opentelemetry.trace import Status, StatusCode
from playwright.async_api import Error as BrowserError
from playwright.async_api import Locator, Page
from pydantic import JsonValue

from applybench.agents.base import Context
from applybench.agents.view import Control, Item, Reader, Text, View

ACTION_TIMEOUT = 5000
# A page counts as settled when it looked the same twice, this many seconds apart.
STILL = 0.25
SETTLE_LIMIT = 6.0

_TYPED = frozenset({"text field", "long text field", "number field", "date field", "search box"})
_CLICKED = frozenset({"button", "link", "option", "checkbox", "radio button"})
# A comma in front of three digits groups them. Anywhere else it is a decimal point.
_GROUPED = re.compile(r"[1-9]\d{0,2}(,\d{3})+(\.\d+)?")


class ToolError(Exception):
    """The action was not possible. The text tells the model why, and what changed meanwhile."""

    @property
    def reason(self) -> str:
        return str(self).split("\n", 1)[0]


class Tool(NamedTuple):
    """A tool as a model gets to know it. Parameters are JSON schemas, and all are required."""

    name: str
    description: str
    parameters: Mapping[str, Mapping[str, JsonValue]]

    def schema(self) -> dict[str, JsonValue]:
        properties: dict[str, JsonValue] = {
            name: dict(schema) for name, schema in self.parameters.items()
        }
        required: list[JsonValue] = list(self.parameters)
        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }


_ELEMENT: Mapping[str, JsonValue] = {
    "type": "integer",
    "description": "Number of the element, as it stands in square brackets",
}
TOOLS = (
    Tool("read_page", "Read the whole page again.", {}),
    Tool(
        "fill",
        "Type into a text, number or date field or a search box. It replaces what the field held, "
        "so an empty text clears it. A search box then shows options to click.",
        {"element": _ELEMENT, "text": {"type": "string"}},
    ),
    Tool(
        "choose",
        "Choose an option of a list. An empty option takes the choice back.",
        {"element": _ELEMENT, "option": {"type": "string"}},
    ),
    Tool(
        "click",
        "Click a button, a link, an option, a checkbox or a radio button.",
        {"element": _ELEMENT},
    ),
    Tool("upload_resume", "Put the candidate's resume into a file field.", {"element": _ELEMENT}),
    Tool(
        "open_address",
        "Open another address in the browser.",
        {"address": {"type": "string", "description": "Complete, with http:// or https://"}},
    ),
    Tool("go_back", "Go back to the page before.", {}),
)


def _reason(failure: BrowserError) -> str:
    """The first line of the browser's complaint. The rest is a log of its attempts."""
    return failure.message.splitlines()[0]


def _number(value: JsonValue) -> int | None:
    """Some models write the number of an element as a text or as 5.0."""
    try:
        number = float(str(value))
    except ValueError:
        return None
    return int(number) if number.is_integer() else None


def _text(name: str, value: JsonValue) -> str:
    """What goes into a form as it stands, so a missing value must not become the word None."""
    if isinstance(value, str):
        return value
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ToolError(f"{name} has to be a text, not {json.dumps(value)}")
    return str(value)


def _plain_number(text: str) -> str:
    """A number the way a form takes it: no groups of digits and a decimal point."""
    text = "".join(text.split())
    return text.replace(",", "" if _GROUPED.fullmatch(text) else ".")


def _is_date(text: str) -> bool:
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def difference(before: View, after: View) -> str:
    """What is new or gone, under the question it belongs to. Of another page, everything."""
    if before.address != after.address:
        return f"This is a new page:\n{after.text()}"
    came: list[Item] = []
    went: list[Item] = []
    # The same words can stand on a page twice, so it is their place that tells what is new.
    steps = SequenceMatcher(None, before.items, after.items, autojunk=False).get_opcodes()
    for kind, first, last, since, until in steps:
        if kind != "equal":
            went += before.items[first:last]
            came += after.items[since:until]
    present = after.controls()
    parts = {
        "Now on the page": [it for it in came if it not in went],
        "No longer on the page": [
            it
            for it in went
            if it not in came and (isinstance(it, Text) or it.number not in present)
        ],
    }
    told = [f"{what}:\n{View('', tuple(items)).text()}" for what, items in parts.items() if items]
    return "\n".join(told) or "Nothing changed on the page."


@asynccontextmanager
async def traced(
    context: Context,
    page: Page,
    name: str,
    arguments: Mapping[str, JsonValue],
    why: str,
    *,
    kind: str = "",
    named: str = "",
    place: Locator | Sequence[float] | None = None,
) -> AsyncIterator[Callable[[str], None]]:
    """Keeps a trace of one action, with pictures if there is a camera.

    `kind`, `named` and `place` are about the element it is aimed at. What comes out takes the
    answer of the action.
    """
    with context.tracer.start_as_current_span(
        f"execute_tool {name}", record_exception=False, set_status_on_exception=False
    ) as span:
        span.set_attributes(
            {
                "gen_ai.operation.name": "execute_tool",
                "gen_ai.tool.name": name,
                "gen_ai.tool.type": "function",
                "gen_ai.tool.call.arguments": dict(arguments),
                "applybench.element.kind": kind,
                "applybench.element.name": named,
                "applybench.why": why,
            }
        )
        if context.camera:
            span.set_attributes(await context.camera.aim(page, place))
        try:
            yield lambda answer: span.set_attribute("gen_ai.tool.call.result", answer)
        except ToolError as failure:
            span.set_attribute("error.type", "refused")
            span.set_status(Status(StatusCode.ERROR, str(failure)))
            raise
        except asyncio.CancelledError:
            span.set_attribute("error.type", "cancelled")
            span.set_status(Status(StatusCode.ERROR, "The run ended before this was done."))
            raise
        finally:
            if context.camera:
                span.set_attributes(await context.camera.look(page))


async def at_rest[T](look: Callable[[], Awaitable[T]]) -> T:
    """What a look at the page finds once two in a row find the same."""
    deadline = time.monotonic() + SETTLE_LIMIT
    last = await look()
    while time.monotonic() < deadline:
        await asyncio.sleep(STILL)
        now = await look()
        if now == last:
            break
        last = now
    return last


class BrowserTools:
    """One page, driven by the numbers that its last reading gave to the elements."""

    def __init__(self, context: Context) -> None:
        self.page = context.page
        self._context = context
        self._reader = Reader(context.page)
        self._view = View("", ())

    async def view(self) -> View:
        """The page once it has stopped changing."""
        self._view = await at_rest(self._read)
        return self._view

    async def _read(self) -> View:
        for _ in range(3):
            try:
                return await self._reader.read()
            except BrowserError:
                # In the middle of a navigation there is nothing to read.
                await self.page.wait_for_load_state(timeout=ACTION_TIMEOUT)
        return await self._reader.read()

    async def read_page(self) -> str:
        return (await self.view()).text()

    async def fill(self, element: int, text: str) -> str:
        control, place = self._find(element, _TYPED, "takes no text")
        if control.kind == "number field":
            text = _plain_number(text)
        # The browser drops a date it cannot read without a word.
        if control.kind == "date field" and text and not _is_date(text):
            raise ToolError(f"{text!r} is not a date. Write it as YYYY-MM-DD.")
        return await self._do(lambda: place.fill(text, timeout=ACTION_TIMEOUT))

    async def choose(self, element: int, option: str) -> str:
        control, place = self._find(element, frozenset({"list"}), "is not a list")
        if option and option not in control.options:
            raise ToolError(f"{option!r} is not an option. Options: {' | '.join(control.options)}")
        if not option:
            return await self._do(lambda: place.select_option(value="", timeout=ACTION_TIMEOUT))
        return await self._do(lambda: place.select_option(label=option, timeout=ACTION_TIMEOUT))

    async def click(self, element: int) -> str:
        _, place = self._find(element, _CLICKED, "cannot be clicked")
        return await self._do(lambda: place.click(timeout=ACTION_TIMEOUT))

    async def upload_resume(self, element: int) -> str:
        _, place = self._find(element, frozenset({"file field"}), "takes no file")
        return await self._do(
            lambda: place.set_input_files(self._context.resume_path, timeout=ACTION_TIMEOUT)
        )

    async def open_address(self, address: str) -> str:
        if "://" not in address:
            raise ToolError("the address has to be complete, starting with http:// or https://")
        return await self._do(lambda: self.page.goto(address, timeout=2 * ACTION_TIMEOUT))

    async def go_back(self) -> str:
        return await self._do(lambda: self.page.go_back(timeout=ACTION_TIMEOUT))

    async def call(self, name: str, arguments: Mapping[str, JsonValue], why: str = "") -> str:
        """Runs a tool by its name and keeps a trace of it. `why` is for whoever reads the trace.

        Whatever is wrong comes back as a ToolError.
        """
        element = self._view.controls().get(_number(arguments.get("element")) or 0)
        async with traced(
            self._context,
            self.page,
            name,
            arguments,
            why,
            kind=element.kind if element else "",
            named=element.whole_name() if element else "",
            place=self._place(element) if element else None,
        ) as answered:
            answer = await self._call(name, arguments)
            answered(answer)
            return answer

    async def _call(self, name: str, arguments: Mapping[str, JsonValue]) -> str:
        tool = next((tool for tool in TOOLS if tool.name == name), None)
        if tool is None:
            raise ToolError(f"there is no tool {name}. Tools: {', '.join(t.name for t in TOOLS)}")
        if set(arguments) != set(tool.parameters):
            raise ToolError(f"{name} takes these arguments: {', '.join(tool.parameters) or 'none'}")
        given: dict[str, int | str] = {}
        for argument, value in arguments.items():
            if argument != "element":
                given[argument] = _text(argument, value)
            elif (element := _number(value)) is not None:
                given[argument] = element
            else:
                raise ToolError(f"element has to be a number, not {json.dumps(value)}")
        action: Callable[..., Awaitable[str]] = getattr(self, name)
        return await action(**given)

    def _find(self, element: int, kinds: frozenset[str], otherwise: str) -> tuple[Control, Locator]:
        control = self._view.controls().get(element)
        if control is None:
            raise ToolError(f"there is no element {element} on this page. Read the page again.")
        if control.kind not in kinds:
            raise ToolError(f"element {element} is a {control.kind} and {otherwise}")
        return control, self._place(control)

    def _place(self, control: Control) -> Locator:
        return self.page.locator(f"aria-ref={control.ref}")

    async def _do(self, action: Callable[[], Awaitable[object]]) -> str:
        before, trouble = self._view, ""
        try:
            await action()
        except BrowserError as failure:
            trouble = _reason(failure)
        changed = difference(before, await self.view())
        if trouble:
            raise ToolError(f"{trouble}\n{changed}")
        return changed
