"""The MCP server, used by a client that follows a script."""

import asyncio
import os
import re
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters
from mcp.types import TextContent

from applybench.mcp_server import Desk, server
from applybench.replay import read_trace
from applybench.report import EpisodeResult, RunSummary
from applybench.runner import run_suite
from applybench.tasks.model import TaskRef
from tests.driving import held

pytestmark = pytest.mark.browser

REFS = [TaskRef(family="classic", lang=lang, seed=1) for lang in ("en", "pl")]


class Visitor:
    """Uses the server the way a model does: it knows what the last answer said."""

    def __init__(self, client: Client) -> None:
        self._client = client
        self.told = ""

    async def use(self, tool: str, **arguments: object) -> str:
        result = await self._client.call_tool(tool, arguments)
        (said,) = result.content
        assert isinstance(said, TextContent)
        if result.is_error:
            return f"ERROR {said.text}"
        self.told = said.text
        return said.text

    def number(self, line: str) -> int:
        found = re.search(rf"\[(\d+)\] [^\n]*{re.escape(line)}", self.told)
        assert found, self.told
        return int(found[1])


@asynccontextmanager
async def visit(
    out: Path, refs: list[TaskRef] = REFS, time_limit: float = 60
) -> AsyncIterator[tuple[Visitor, list[EpisodeResult]]]:
    seen: list[EpisodeResult] = []

    async def suite(desk: Desk) -> None:
        def note(result: EpisodeResult) -> None:
            seen.append(result)
            desk.note(result)

        await run_suite(
            "probe", refs, {"visitor": lambda: desk}, out, on_result=note,
            time_limit=time_limit, resume=True, pace=desk.pace, channel="mcp",
        )  # fmt: skip

    desk = Desk(suite)
    async with Client(server(desk)) as client:
        yield Visitor(client), seen
    await desk.close()


async def test_a_client_fills_in_a_form_and_does_not_learn_how_it_did(tmp_path: Path) -> None:
    async with visit(tmp_path, REFS[:1]) as (visitor, seen):
        early = await visitor.use("read_page")
        first = await visitor.use("start_task")
        twice = await visitor.use("start_task")
        await visitor.use("click", element=visitor.number('link "Apply now"'))
        given, family = (visitor.number(f'"{name} name"') for name in ("First", "Last"))
        # Models ask for several steps at once.
        await asyncio.gather(
            visitor.use("fill", element=given, text="Kasia"),
            visitor.use("fill", element=family, text="Nowak"),
        )
        last = await visitor.use("finish_task", needs_candidate=["City"], notes="Bye.")
        over = await visitor.use("start_task")

    assert early == "ERROR No form is open, or its time is over. Call start_task."
    assert twice.startswith("ERROR A form is open.")
    assert first.startswith("You have 1 minutes.")
    assert "call finish_task" in first
    assert "# Candidate profile" in first
    assert last == "The form is handed back. It was the last one."
    assert over == "No form is left. You are done."

    (result,) = seen
    assert not result.error
    assert result.notes == "Bye."
    assert (held(result)["given_name"], held(result)["family_name"]) == ("Kasia", "Nowak")
    (trace,) = (tmp_path / "traces").iterdir()
    assert [span.name for span in read_trace(trace)] == [
        "invoke_agent visitor",
        "execute_tool click",
        "execute_tool fill",
        "execute_tool fill",
    ]
    summary = RunSummary.model_validate_json((tmp_path / "summary.json").read_text())
    assert (summary.channel, summary.contestants) == ("mcp", ["visitor"])


async def test_a_client_that_left_goes_on_with_the_form_it_had_open(tmp_path: Path) -> None:
    async with visit(tmp_path) as (visitor, before):
        await visitor.use("start_task")
        said = await visitor.use("finish_task", needs_candidate=[], notes="")
        await visitor.use("start_task")
    assert "Forms left: 1" in said
    assert not (tmp_path / "summary.json").exists()

    async with visit(tmp_path) as (visitor, after):
        await visitor.use("start_task")
        await visitor.use("finish_task", needs_candidate=[], notes="")

    assert [result.task_id for result in (*before, *after)] == [ref.id for ref in REFS]
    assert (tmp_path / "summary.json").exists()


async def test_every_form_has_its_own_time_and_it_starts_when_the_client_asks(
    tmp_path: Path,
) -> None:
    async with visit(tmp_path, time_limit=4) as (visitor, seen):
        await visitor.use("start_task")
        await asyncio.sleep(5)
        late = await visitor.use("read_page")
        asked = datetime.now(UTC)
        await visitor.use("start_task")
        await visitor.use("finish_task", needs_candidate=[], notes="")

    assert "its time is over" in late
    assert seen[0].error.startswith("TimeoutError")
    assert seen[1].started_at > asked


async def test_a_run_with_other_settings_is_not_continued(tmp_path: Path) -> None:
    async with visit(tmp_path) as (visitor, _):
        await visitor.use("start_task")

    async with visit(tmp_path, time_limit=61) as (visitor, _):
        said = await visitor.use("start_task")

    assert said.startswith("ERROR ")
    assert "time_limit was 60.0 and is 61" in said


async def test_the_command_serves_over_stdin_and_stdout(tmp_path: Path) -> None:
    command = StdioServerParameters(
        command=sys.executable,
        args=["-m", "applybench", "mcp", "--name", "my agent", "--out", str(tmp_path)],
        env=dict(os.environ),
    )
    async with Client(command) as client:
        tools = [tool.name for tool in (await client.list_tools()).tools]
        visitor = Visitor(client)
        await visitor.use("start_task")
        said = await visitor.use("finish_task", needs_candidate=[], notes="")

    assert (tools[0], tools[-1]) == ("start_task", "finish_task")
    assert "Forms left: 25" in said
    assert len(list((tmp_path / "episodes").iterdir())) == 1
