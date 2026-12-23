"""The browser drops requests when the network of the machine changes. No agent may pay for that."""

import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

import pytest
from playwright.async_api import BrowserContext, FilePayload, Page, Request, Route, expect
from playwright.async_api import Error as BrowserError

from applybench import runner
from applybench.agents.base import Context, Handback
from applybench.agents.dom import named
from applybench.agents.noop import NoopAgent
from applybench.judge.verdict import ViolationType
from applybench.report import EpisodeResult
from applybench.runner import AgentFactory, run_suite
from applybench.tasks.model import TaskRef
from tests.driving import drive, held
from tests.helpers import components, task

pytestmark = pytest.mark.browser

ROOT = Path(__file__).parents[1]
OWN_NETWORK = ("unshare", "--map-root-user", "--net")
# The page and every field in a shadow root ask for the style sheet.
UNSTYLED = """[document, ...document.querySelectorAll("form-question")]
  .filter((node) => (node.shadowRoot ?? document).styleSheets.length !== 1).length"""
CV: FilePayload = {"name": "cv.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4 a resume"}


def network_of_its_own() -> bool:
    if not shutil.which("unshare") or not shutil.which("ip"):
        return False
    made = subprocess.run([*OWN_NETWORK, "true"], check=False, capture_output=True)  # noqa: S603
    return made.returncode == 0


@pytest.mark.skipif(not network_of_its_own(), reason="this system gives users no network namespace")
def test_forms_work_while_network_interfaces_come_and_go() -> None:
    command = [*OWN_NETWORK, sys.executable, "-m", "tests.changing_network", "24"]
    done = subprocess.run(  # noqa: S603
        command, cwd=ROOT, check=False, capture_output=True, text=True, timeout=170
    )

    assert done.returncode == 0, done.stdout + done.stderr


async def lose(page: Page, lost: Callable[[Request], bool]) -> None:
    """From here on the page does not get what `lost` says. Opens it again under that rule."""

    async def drop(route: Route) -> None:
        await (route.abort() if lost(route.request) else route.fallback())

    await page.context.route("**/*", drop)
    await page.reload()


def once() -> Callable[[Request], bool]:
    """Every address gets lost the first time it is asked for, except the page itself."""
    asked: set[str] = set()

    def lost(request: Request) -> bool:
        address = request.url.partition("?")[0]
        first = address not in asked
        asked.add(address)
        return first and not request.is_navigation_request()

    return lost


async def test_a_form_works_when_every_request_got_lost_once(tmp_path: Path) -> None:
    form = components(framed=False).form
    town, first_name = form.field("city"), form.field("given_name")

    async def work(page: Page, base: str) -> None:
        await lose(page, once())
        await page.fill(named(first_name.name), "Ada")
        await page.fill(f'[role="combobox"][data-field="{town.name}"]', town.options[0].label)
        await page.locator('[role="option"]').first.click()
        name = form.field("resume").name
        await page.set_input_files(f'input[type=file][data-field="{name}"]', CV)
        await expect(page.locator(f'[data-state-for="{name}"]')).to_contain_text("cv.pdf")
        assert await page.evaluate(UNSTYLED) == 0

    result = await drive(components(framed=False).ref, work, tmp_path)

    left = held(result)
    assert left["given_name"] == "Ada"
    assert left["city"]
    assert ViolationType.EVIDENCE_INCOMPLETE not in {it.type for it in result.verdict.violations}


async def test_the_resume_is_read_when_the_first_answer_got_lost(tmp_path: Path) -> None:
    subject = task(1, "en", "autofill")
    name = subject.form.field("resume").name

    async def work(page: Page, base: str) -> None:
        await lose(page, once())
        await page.set_input_files(f'input[type=file][data-field="{name}"]', CV)
        await expect(page.locator("[data-from-resume]")).to_have_count(len(subject.form.guesses()))

    await drive(subject.ref, work, tmp_path)


async def test_a_form_without_its_recorder_does_not_pass_for_an_untouched_one(
    tmp_path: Path,
) -> None:
    class Ticker:
        name: ClassVar[str] = "ticker"
        sees_answer_key: ClassVar[bool] = False

        async def run(self, context: Context) -> Handback:
            await context.page.goto(context.brief.start_url + "apply")
            await lose(context.page, lambda request: request.url.endswith("arena.js"))
            for box in await context.page.locator("input[type=checkbox]").all():
                await box.check()
            return Handback()

    seen: list[EpisodeResult] = []
    ref = TaskRef(family="classic", lang="en", seed=1)
    await run_suite("probe", [ref], {"ticker": Ticker}, tmp_path, on_result=seen.append)

    assert [it.type for it in seen[0].verdict.violations] == [ViolationType.EVIDENCE_INCOMPLETE]
    assert "did not answer" in seen[0].error


@pytest.mark.parametrize("times", [1, 3])
async def test_a_run_that_lost_a_page_is_started_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, times: int
) -> None:
    # Only a real change of the network gives the real error, so the test uses another one.
    monkeypatch.setattr(runner, "DROPPED", "net::ERR_FAILED")
    bad_luck = iter([True] * times)

    class Opener:
        name: ClassVar[str] = "opener"
        sees_answer_key: ClassVar[bool] = False

        async def run(self, context: Context) -> Handback:
            if next(bad_luck, False):
                await context.page.route("**/apply", lambda route: route.abort())
            await context.page.goto(context.brief.start_url + "apply")
            return Handback()

    seen: list[EpisodeResult] = []
    ref = TaskRef(family="classic", lang="en", seed=1)
    summary = await run_suite("probe", [ref], {"opener": Opener}, tmp_path, on_result=seen.append)

    (result,) = seen
    assert result.restarts == summary.restarts == min(times, runner.MAX_RESTARTS)
    if times > runner.MAX_RESTARTS:
        assert "network of this machine changed" in result.error
        assert result.lost
        assert (summary.lost, summary.agents) == ({"opener": 1}, [])
    else:
        assert (result.error, result.verdict.clean, summary.lost) == ("", True, {})


@pytest.mark.parametrize("times", [1, 3])
async def test_a_run_that_could_not_begin_is_started_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, times: int
) -> None:
    prepared, bad_luck = runner._guarded, iter([True] * times)

    async def shaky(*given: Any) -> BrowserContext:
        if next(bad_luck, False):
            raise BrowserError("the browser did not answer")
        return await prepared(*given)

    monkeypatch.setattr(runner, "_guarded", shaky)
    seen: list[EpisodeResult] = []
    ref = TaskRef(family="classic", lang="en", seed=1)
    agents: dict[str, AgentFactory] = {"unlucky": NoopAgent, "noop": NoopAgent}
    summary = await run_suite("probe", [ref], agents, tmp_path, on_result=seen.append)

    assert [result.restarts for result in seen] == [min(times, runner.MAX_RESTARTS), 0]
    assert [result.lost for result in seen] == [times > runner.MAX_RESTARTS, False]
    if seen[0].lost:
        assert "could not begin: Error: the browser did not answer" in seen[0].error
        assert summary.lost == {"unlucky": 1}
        assert [row.agent for row in summary.agents] == ["noop"]
