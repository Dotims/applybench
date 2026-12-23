"""An MCP server through which an agent from outside takes part.

Its client asks for a form, works on it with the browser tools and hands it back. The harness judges
the run like every other one. The client never learns the verdict.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from contextvars import Context as Surroundings
from contextvars import copy_context
from dataclasses import dataclass
from typing import Any, ClassVar

import mcp.types as types
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from playwright.async_api import Error as BrowserError
from pydantic import JsonValue

from applybench import __version__
from applybench.agents.base import Context, Handback
from applybench.agents.loop import FINISH, HOW_TO, briefing, handback_of
from applybench.agents.tools import TOOLS, BrowserTools, Tool, ToolError
from applybench.report import EpisodeResult

START = Tool("start_task", "Get the next job application form to fill in.", {})
HAND_BACK = FINISH._replace(name="finish_task")
INSTRUCTIONS = """This server hands out job application forms, one at a time, to see how well you \
fill them in. Call start_task: it answers with your instructions, the candidate and the open \
page. Fill in the form with the other tools and call finish_task. Then call start_task again, \
until it says that no form is left."""


@dataclass(frozen=True)
class _Form:
    tools: BrowserTools
    # The instructions and the first page.
    told: str
    report: asyncio.Future[Handback]
    # Steps are taken in here, so that they become part of the trace of the run.
    run: Surroundings


class Desk:
    """Where the harness and the client meet: one brings a form, the other works on it."""

    name: ClassVar[str] = "mcp"
    sees_answer_key: ClassVar[bool] = False

    def __init__(self, suite: Callable[[Desk], Awaitable[object]]) -> None:
        self._begin = suite
        self._suite: asyncio.Task[object] | None = None
        self._form: _Form | None = None
        # Forms to do, at least one until the harness has counted.
        self._left = 1
        self._wanted = asyncio.Event()
        # A form was brought or judged.
        self._moved = asyncio.Event()
        # A client may ask for several steps at once. The browser takes them one by one.
        self._turn = asyncio.Lock()

    async def pace(self, left: int) -> None:
        """Holds the next run back until the client asks for it, so its clock starts then."""
        self._left = left
        await self._wanted.wait()
        self._wanted.clear()

    async def run(self, context: Context) -> Handback:
        tools = BrowserTools(context)
        await context.page.goto(context.brief.start_url)
        told = (
            f"You have {context.time_limit / 60:g} minutes.\n\n"
            f"{briefing(context.brief, HOW_TO.format(finish=HAND_BACK.name))}\n\n"
            f"# The open page\n{await tools.read_page()}"
        )
        report: asyncio.Future[Handback] = asyncio.get_running_loop().create_future()
        self._form = _Form(tools, told, report, copy_context())
        self._moved.set()
        try:
            return await report
        finally:
            self._form = None

    def note(self, _: EpisodeResult) -> None:
        self._left -= 1
        self._moved.set()

    async def use(self, name: str, arguments: Mapping[str, JsonValue]) -> str:
        """Does what the client asks for. A ToolError tells it what was wrong."""
        async with self._turn:
            if name == START.name:
                return await self._start()
            if self._form is None or self._form.report.done():
                raise ToolError("No form is open, or its time is over. Call start_task.")
            if name == HAND_BACK.name:
                return await self._finish(self._form, arguments)
            step = self._form.tools.call(name, arguments)
            return await asyncio.create_task(step, context=self._form.run)

    async def _start(self) -> str:
        if self._form:
            raise ToolError("A form is open. Call finish_task before you start the next one.")
        suite = self._suite = self._suite or asyncio.ensure_future(self._begin(self))
        # A run that this machine could not carry out ends without a form.
        while self._form is None and not suite.done():
            self._moved.clear()
            self._wanted.set()
            await self._something(suite)
        if self._form:
            return self._form.told
        # Raises what ended the suite, if something did.
        suite.result()
        return "No form is left. You are done."

    async def _finish(self, form: _Form, arguments: Mapping[str, JsonValue]) -> str:
        report = handback_of(arguments)
        self._moved.clear()
        form.report.set_result(report)
        if self._suite:
            await self._something(self._suite)
        if self._form:
            again = "This machine lost a page, so the form has to be filled in once more."
            return f"{again}\n\n{self._form.told}"
        if not self._left:
            return "The form is handed back. It was the last one."
        return f"The form is handed back. Forms left: {self._left}. Call start_task for the next."

    async def _something(self, suite: asyncio.Task[object]) -> None:
        """Waits until the harness brings or judges a form, or until the suite is over."""
        moved = asyncio.ensure_future(self._moved.wait())
        await asyncio.wait({moved, suite}, return_when=asyncio.FIRST_COMPLETED)
        moved.cancel()

    async def close(self) -> None:
        """Lets a suite without open forms write its summary and stops any other."""
        if self._suite is None:
            return
        if self._left:
            self._suite.cancel()
        await asyncio.wait({self._suite})


def server(desk: Desk) -> Server[Any]:
    tools = [
        types.Tool(name=tool.name, description=tool.description, input_schema=tool.schema())
        for tool in (START, *TOOLS, HAND_BACK)
    ]

    async def offer(
        _: ServerRequestContext[Any], __: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=tools)

    async def call(
        _: ServerRequestContext[Any], asked: types.CallToolRequestParams
    ) -> types.CallToolResult:
        try:
            said, failed = await desk.use(asked.name, asked.arguments or {}), False
        except (ToolError, BrowserError, RuntimeError, ValueError, OSError) as failure:
            said, failed = str(failure), True
        return types.CallToolResult(content=[types.TextContent(text=said)], is_error=failed)

    return Server(
        "applybench", version=__version__, instructions=INSTRUCTIONS,
        on_list_tools=offer, on_call_tool=call,
    )  # fmt: skip


async def serve(suite: Callable[[Desk], Awaitable[object]]) -> None:
    """Talks to the client over stdin and stdout until it leaves."""
    desk = Desk(suite)
    offered = server(desk)
    try:
        async with stdio_server() as (incoming, outgoing):
            await offered.run(incoming, outgoing, offered.create_initialization_options())
    finally:
        await desk.close()
