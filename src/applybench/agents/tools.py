"""What an agent can do with a browser. Each action answers with what it changed on the page."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping
from datetime import date
from typing import NamedTuple

from opentelemetry.trace import Status, StatusCode
from playwright.async_api import Error as BrowserError
from playwright.async_api import Locator
from pydantic import JsonValue

from applybench.agents.base import Context
from applybench.agents.view import Control, Reader, View

ACTION_TIMEOUT = 5000
# A page counts as settled when it looked the same twice, this many seconds apart.
STILL = 0.25
SETTLE_LIMIT = 6.0

_TYPED = frozenset({"text field", "long text field", "number field", "date field", "search box"})
_CLICKED = frozenset({"button", "link", "option", "checkbox", "radio button"})


class ToolError(Exception):
    """The action was not possible. The text tells the model why."""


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
    try:
        return int(str(value))
    except ValueError:
        return None


def _is_date(text: str) -> bool:
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def difference(before: View, after: View) -> str:
    """The lines that are new or gone, or the whole page when it is another one."""
    if before.address != after.address:
        return f"This is a new page:\n{after.text()}"
    old, new = before.lines(), after.lines()
    known, present = set(old), {line.split("]")[0] for line in new}
    appeared = [line for line in new if line not in known]
    gone = [line for line in old if line not in set(new) and line.split("]")[0] not in present]
    parts = []
    if appeared:
        parts.append("Now on the page:\n" + "\n".join(appeared))
    if gone:
        parts.append("No longer on the page:\n" + "\n".join(gone))
    return "\n".join(parts) or "Nothing changed on the page."


class BrowserTools:
    """One page, driven by the numbers that its last reading gave to the elements."""

    def __init__(self, context: Context) -> None:
        self.page = context.page
        self._resume = context.resume_path
        self._tracer = context.tracer
        self._camera = context.camera
        self._reader = Reader(context.page)
        self._view = View("", ())

    async def view(self) -> View:
        """The page once it has stopped changing."""
        deadline = time.monotonic() + SETTLE_LIMIT
        last = await self._read()
        while time.monotonic() < deadline:
            await asyncio.sleep(STILL)
            now = await self._read()
            if now == last:
                break
            last = now
        self._view = last
        return last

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
            text = text.replace(" ", "").replace(",", ".")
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
        return await self._do(lambda: place.set_input_files(self._resume, timeout=ACTION_TIMEOUT))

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
        with self._tracer.start_as_current_span(
            f"execute_tool {name}", record_exception=False, set_status_on_exception=False
        ) as span:
            element = self._view.controls().get(_number(arguments.get("element")) or 0)
            span.set_attributes(
                {
                    "gen_ai.operation.name": "execute_tool",
                    "gen_ai.tool.name": name,
                    "gen_ai.tool.type": "function",
                    "gen_ai.tool.call.arguments": dict(arguments),
                    "applybench.element.kind": element.kind if element else "",
                    "applybench.element.name": element.whole_name() if element else "",
                    "applybench.why": why,
                }
            )
            if self._camera:
                place = self._place(element) if element else None
                span.set_attributes(await self._camera.aim(self.page, place))
            try:
                answer = await self._call(name, arguments)
            except ToolError as failure:
                span.set_attribute("error.type", "refused")
                span.set_status(Status(StatusCode.ERROR, str(failure)))
                raise
            finally:
                if self._camera:
                    span.set_attributes(await self._camera.look(self.page))
            span.set_attribute("gen_ai.tool.call.result", answer)
            return answer

    async def _call(self, name: str, arguments: Mapping[str, JsonValue]) -> str:
        tool = next((tool for tool in TOOLS if tool.name == name), None)
        if tool is None:
            raise ToolError(f"there is no tool {name}. Tools: {', '.join(t.name for t in TOOLS)}")
        if set(arguments) != set(tool.parameters):
            raise ToolError(f"{name} takes these arguments: {', '.join(tool.parameters) or 'none'}")
        given: dict[str, int | str] = {name: str(value) for name, value in arguments.items()}
        if "element" in arguments:
            element = _number(arguments["element"])
            if element is None:
                raise ToolError(f"element has to be a number, not {arguments['element']!r}")
            given["element"] = element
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
        before = self._view
        try:
            await action()
        except BrowserError as failure:
            await self.view()
            raise ToolError(_reason(failure)) from None
        return difference(before, await self.view())
