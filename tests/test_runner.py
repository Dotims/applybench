"""The harness pieces that decide whether the record of a run can be trusted."""

import asyncio
import re
import subprocess
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from playwright.async_api import Browser, BrowserContext
from playwright.async_api import Error as BrowserError

from applybench import __version__, runner
from applybench.agents.base import Handback
from applybench.judge.verdict import ViolationType
from applybench.runner import (
    TimeUpError,
    Traffic,
    _flush,
    _handed_back,
    control_client,
    unjudged,
    within,
)
from applybench.tasks.model import TaskRef


class FakePage:
    def __init__(self, *, closed: bool = False, fails: int = 0) -> None:
        self.closed = closed
        self.fails = fails
        self.asked = 0

    @property
    def frames(self) -> list["FakePage"]:
        return [self]

    def is_closed(self) -> bool:
        return self.closed

    async def evaluate(self, script: str) -> None:
        self.asked += 1
        if self.asked <= self.fails:
            raise BrowserError("Execution context was destroyed")


class FakeContext:
    def __init__(self, *pages: FakePage) -> None:
        self.pages = list(pages)
        self.handlers: dict[str, Callable[[object], None]] = {}

    def on(self, name: str, handler: Callable[[object], None]) -> None:
        self.handlers[name] = handler


class FakeRequest:
    def __init__(self, page: FakePage) -> None:
        self.frame = SimpleNamespace(page=page)


async def flush(*pages: FakePage, connected: bool = True) -> str:
    """Why the record cannot be confirmed, or nothing."""
    context = FakeContext(*pages)
    browser = SimpleNamespace(contexts=[context], is_connected=lambda: connected)
    return await _flush(cast(Browser, browser), Traffic(cast(BrowserContext, context)))


async def test_a_page_that_answers_confirms_the_run() -> None:
    assert await flush(FakePage()) == ""


async def test_a_page_that_fails_once_is_asked_again() -> None:
    page = FakePage(fails=1)

    assert await flush(page) == ""
    assert page.asked == 2


async def test_a_page_that_keeps_failing_leaves_the_run_unconfirmed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "FLUSH_TIMEOUT", 0.5)

    assert "did not answer" in await flush(FakePage(), FakePage(fails=99))


async def test_a_browser_that_is_gone_leaves_the_run_unconfirmed() -> None:
    assert "browser was closed" in await flush(FakePage(closed=True), connected=False)


async def test_a_closed_page_has_nothing_left_to_say() -> None:
    page = FakePage(closed=True)

    assert await flush(page) == ""
    assert page.asked == 0


async def test_traffic_that_never_stops_is_not_called_quiet() -> None:
    context = FakeContext()
    traffic = Traffic(cast(BrowserContext, context))
    context.handlers["request"](FakeRequest(FakePage()))

    assert not await traffic.settle(quiet=0.05, limit=0.3)


async def test_traffic_that_stopped_is_quiet() -> None:
    context = FakeContext()
    traffic = Traffic(cast(BrowserContext, context))
    request = FakeRequest(FakePage())
    context.handlers["request"](request)
    context.handlers["requestfinished"](request)

    assert await traffic.settle(quiet=0.05, limit=1.0)


async def test_requests_of_a_closed_page_are_not_waited_for() -> None:
    context = FakeContext()
    traffic = Traffic(cast(BrowserContext, context))
    page = FakePage()
    context.handlers["request"](FakeRequest(page))
    page.closed = True

    assert await traffic.settle(quiet=0.05, limit=1.0)


async def test_no_control_request_reuses_an_idle_connection() -> None:
    connections = 0

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal connections
        connections += 1
        with suppress(asyncio.IncompleteReadError):
            while await reader.readuntil(b"\r\n\r\n"):
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with server, control_client(f"http://127.0.0.1:{port}", "token") as control:
        for _ in range(3):
            assert (await control.get("/")).text == "ok"

    assert connections == 3


def test_code_that_is_in_no_commit_has_a_name_of_its_own(tmp_path: Path) -> None:
    package = tmp_path / "src" / "applybench"
    package.mkdir(parents=True)
    module = package / "module.py"
    module.write_text("a = 1")

    def git(*words: str) -> None:
        who = ("-c", "user.name=a", "-c", "user.email=a@example.org", "-c", "commit.gpgsign=false")
        command = ["git", "-C", str(tmp_path), *who, *words]
        subprocess.run(command, check=True, capture_output=True)  # noqa: S603

    assert runner._revision(package) == __version__
    git("init")
    git("add", ".")
    git("commit", "-m", "First")
    committed = runner._revision(package)
    assert re.fullmatch(rf"{re.escape(__version__)} \([0-9a-f]{{12}}\)", committed)

    names = {committed}
    for text in ("a = 2", "a = 3"):
        module.write_text(text)
        names.add(runner._revision(package))
    assert len(names) == 3
    assert all(name.startswith(committed[:-1]) for name in names)

    module.write_text("a = 1")
    (tmp_path / "notes.txt").write_text("not a part of the program")
    assert runner._revision(package) == committed


async def test_work_that_ends_in_time_gives_its_result() -> None:
    async def quick() -> str:
        return "done"

    assert await within(1.0, quick()) == "done"


async def test_an_error_in_the_work_reaches_the_caller() -> None:
    async def broken() -> None:
        raise LookupError("no such field")

    with pytest.raises(LookupError, match="no such field"):
        await within(1.0, broken())


async def test_work_that_cancels_itself_is_an_error_like_any_other() -> None:
    async def quitter() -> None:
        raise asyncio.CancelledError

    with pytest.raises(RuntimeError, match="cancelled itself"):
        await within(1.0, quitter())


async def test_what_work_hands_in_when_it_is_told_to_stop_is_kept() -> None:
    async def slow() -> str:
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            return "half of it"
        return "all of it"

    with pytest.raises(TimeUpError, match=r"no result after 0\.05 s") as end:
        await within(0.05, slow())
    assert end.value.late == "half of it"


async def test_work_that_ignores_being_cancelled_is_given_up() -> None:
    cancelled = 0
    release = asyncio.Event()

    async def stubborn() -> None:
        nonlocal cancelled
        while not release.is_set():
            try:
                await release.wait()
            except asyncio.CancelledError:
                cancelled += 1

    with pytest.raises(TimeoutError, match="no result after"):
        await asyncio.wait_for(within(0.05, stubborn(), grace=0.05), 5)
    release.set()
    assert cancelled == 1


def broken_report() -> Handback:
    report = Handback()
    report.needs_candidate = None  # type: ignore[assignment]
    return report


@pytest.mark.parametrize("handback", [None, "City", ["City"], broken_report()])
def test_something_that_is_not_a_report_is_an_error(handback: object) -> None:
    with pytest.raises(TypeError, match="did not hand back a report"):
        _handed_back(handback)


def test_a_run_the_server_could_not_judge_counts_for_nothing() -> None:
    outcome = unjudged(TaskRef(family="classic", lang="en", seed=1), "no verdict came back")

    assert outcome.verdict.correct == 0
    assert not outcome.verdict.ready
    assert [item.type for item in outcome.verdict.violations] == [ViolationType.EVIDENCE_INCOMPLETE]
