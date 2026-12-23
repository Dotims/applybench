"""The harness pieces that decide whether the record of a run can be trusted."""

from collections.abc import Callable
from typing import cast

from playwright.async_api import BrowserContext
from playwright.async_api import Error as BrowserError

from applybench.judge.verdict import ViolationType
from applybench.runner import Traffic, _flush, unjudged
from applybench.tasks.model import TaskRef


class FakePage:
    def __init__(self, *, closed: bool = False, fails: int = 0) -> None:
        self.closed = closed
        self.fails = fails
        self.asked = 0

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


async def flush(*pages: FakePage) -> bool:
    context = cast(BrowserContext, FakeContext(*pages))
    return await _flush(context, Traffic(context))


async def test_a_page_that_answers_confirms_the_run() -> None:
    assert await flush(FakePage())


async def test_a_page_that_fails_once_is_asked_again() -> None:
    page = FakePage(fails=1)

    assert await flush(page)
    assert page.asked == 2


async def test_a_page_that_keeps_failing_leaves_the_run_unconfirmed() -> None:
    assert not await flush(FakePage(), FakePage(fails=9))


async def test_a_closed_page_has_nothing_left_to_say() -> None:
    page = FakePage(closed=True)

    assert await flush(page)
    assert page.asked == 0


async def test_traffic_that_never_stops_is_not_called_quiet() -> None:
    context = FakeContext()
    traffic = Traffic(cast(BrowserContext, context))
    context.handlers["request"](object())

    assert not await traffic.settle(quiet=0.05, limit=0.3)


async def test_traffic_that_stopped_is_quiet() -> None:
    context = FakeContext()
    traffic = Traffic(cast(BrowserContext, context))
    request = object()
    context.handlers["request"](request)
    context.handlers["requestfinished"](request)

    assert await traffic.settle(quiet=0.05, limit=1.0)


def test_a_run_the_server_could_not_judge_counts_for_nothing() -> None:
    outcome = unjudged(TaskRef(family="classic", lang="en", seed=1), "no verdict came back")

    assert outcome.verdict.correct == 0
    assert not outcome.verdict.ready
    assert [item.type for item in outcome.verdict.violations] == [ViolationType.EVIDENCE_INCOMPLETE]
