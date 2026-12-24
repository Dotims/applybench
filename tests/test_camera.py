"""Pictures of a run. They show what the agent did and must not change what the page does."""

import asyncio
import json
from pathlib import Path
from typing import ClassVar

import pytest
from playwright.async_api import Page

from applybench.agents.base import Context, Handback
from applybench.agents.dom import scan, upload_file
from applybench.agents.tools import BrowserTools, ToolError
from applybench.replay import Step, read_trace, steps
from applybench.runner import AgentFactory, run_suite
from applybench.tasks.model import TaskRef

pytestmark = pytest.mark.browser

REF = TaskRef(family="classic", lang="en", seed=1)
WIDTH, HEIGHT = 1280, 720


@pytest.fixture(autouse=True)
def patience(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests ask what a picture shows. A busy machine may take its time to take one."""
    monkeypatch.setattr("applybench.camera.PATIENCE", 60.0)
    monkeypatch.setattr("applybench.camera.SETTLED", 60.0)


def number(page: str, line: str) -> int:
    """The number in front of the first line that contains this text."""
    return int(page.split(line)[0].rsplit("[", 1)[1].split("]")[0])


class WithTools:
    name: ClassVar[str] = "with-tools"
    sees_answer_key: ClassVar[bool] = False

    async def run(self, context: Context) -> Handback:
        await context.page.goto(context.brief.start_url)
        tools = BrowserTools(context)
        page = await tools.read_page()
        page = await tools.call("click", {"element": number(page, 'link "Apply now"')})
        name = number(page, 'text field "First name"')
        await tools.call("fill", {"element": name, "text": "Kasia"}, "it asks for the name")
        with pytest.raises(ToolError):
            await tools.call("click", {"element": name})
        return Handback()


class WithoutTools:
    name: ClassVar[str] = "without-tools"
    sees_answer_key: ClassVar[bool] = False

    async def run(self, context: Context) -> Handback:
        await context.page.goto(context.brief.start_url + "apply")
        await context.page.get_by_label("First name").fill("Kasia")
        await context.page.wait_for_timeout(500)
        return Handback()


async def filmed(agent: AgentFactory, out: Path, film: bool = True) -> list[Step]:
    seen: list[str] = []
    await run_suite(
        "probe", [REF], {"a": agent}, out, on_result=lambda it: seen.append(it.error), filmed=film
    )
    assert seen == [""]
    (trace,) = (out / "traces").iterdir()
    return steps(read_trace(trace))


def pictures(out: Path) -> set[str]:
    return {path.name for path in (out / "frames").rglob("*.webp")}


async def test_every_action_has_a_picture_from_before_and_after(tmp_path: Path) -> None:
    begin, fill, refused = [step for step in await filmed(WithTools, tmp_path) if step.before]

    assert begin.title == "click Apply now"
    assert (fill.title, fill.why) == ("fill First name Kasia", "it asks for the name")
    assert [str(change) for change in fill.changes] == ["set: First name = Kasia"]
    assert refused.failed
    assert {begin.before, begin.after, fill.before, fill.after} <= pictures(tmp_path)
    assert begin.before != begin.after == fill.before != fill.after
    for x, y, width, height in (begin.box, fill.box):
        assert 0 <= x < x + width <= WIDTH
        assert 0 <= y < y + height <= HEIGHT
    first = next((tmp_path / "frames").rglob(begin.before)).read_bytes()
    assert (first[:4], first[8:12]) == (b"RIFF", b"WEBP")


async def test_an_agent_with_its_own_tools_is_filmed_when_the_form_changes(tmp_path: Path) -> None:
    changed = [step for step in await filmed(WithoutTools, tmp_path) if step.kind == "form"]
    name = next(step for step in changed if "First name = Kasia" in step.title)

    assert name.after in pictures(tmp_path)
    _, y, width, height = name.box
    assert width > height > 0
    assert 0 <= y <= HEIGHT


async def test_a_picture_shows_nothing_that_came_after_its_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = ["First name", "Last name", "City"]

    class Quick:
        name: ClassVar[str] = "quick"
        sees_answer_key: ClassVar[bool] = False

        async def run(self, context: Context) -> Handback:
            await context.page.goto(context.brief.start_url + "apply")
            for name in names:
                await context.page.get_by_label(name).fill(name)
            return Handback()

    async def written(self: object, page: Page) -> bytes:
        await asyncio.sleep(0.15)
        filled = "[...document.querySelectorAll('input[type=text]')].map((it) => it.value)"
        return json.dumps([it for it in await page.evaluate(filled) if it]).encode()

    monkeypatch.setattr("applybench.camera.Camera._shoot", written)
    found = await filmed(Quick, tmp_path)
    shown = [
        (change.value, json.loads(next((tmp_path / "frames").rglob(step.after)).read_text()))
        for step in found
        for change in step.changes
        if step.after and change.value in names
    ]
    # A machine that is too slow leaves pictures out. The last one is always there.
    assert all(seen == names[: names.index(name) + 1] for name, seen in shown)
    assert shown[-1] == ("City", names)


async def test_a_file_in_the_form_is_filmed_as_well(tmp_path: Path) -> None:
    class Uploading:
        name: ClassVar[str] = "uploading"
        sees_answer_key: ClassVar[bool] = False

        async def run(self, context: Context) -> Handback:
            await context.page.goto(context.brief.start_url + "apply")
            for control in await scan(context.page):
                if control["type"] == "file":
                    await upload_file(context.page, control["name"], str(context.resume_path))
            return Handback()

    found = await filmed(Uploading, tmp_path)
    uploads = [step for step in found if any(it.kind == "upload" for it in step.changes)]
    assert len(uploads) == 2
    assert {upload.after for upload in uploads} <= pictures(tmp_path)
    assert all(upload.box for upload in uploads)


async def test_without_the_option_there_are_no_pictures(tmp_path: Path) -> None:
    found = await filmed(WithTools, tmp_path, film=False)

    assert not (tmp_path / "frames").exists()
    assert not any(step.before or step.after or step.box for step in found)


async def test_the_page_does_not_notice_that_it_is_filmed(tmp_path: Path) -> None:
    noticed: list[str] = []

    class Listening:
        name: ClassVar[str] = "listening"
        sees_answer_key: ClassVar[bool] = False

        async def run(self, context: Context) -> Handback:
            page = context.page
            await page.goto(context.brief.start_url + "apply")
            await page.evaluate(
                """() => {
                  window.noticed = [];
                  for (const kind of ["resize", "scroll", "blur", "visibilitychange"])
                    window.addEventListener(kind, () => window.noticed.push(kind), true);
                }"""
            )
            camera = context.camera
            assert camera
            await camera.aim(page, page.get_by_label("First name"))
            await camera.look(page)
            noticed.extend(await page.evaluate("window.noticed"))
            return Handback()

    await filmed(Listening, tmp_path)
    assert noticed == []


async def test_a_picture_that_fails_does_not_end_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(self: object, page: Page) -> bytes:
        raise TimeoutError

    monkeypatch.setattr("applybench.camera.Camera._shoot", broken)
    fill = next(step for step in await filmed(WithTools, tmp_path) if step.title.startswith("fill"))
    assert (fill.before, fill.after) == ("", "")
    assert fill.box


async def test_a_new_run_in_the_same_place_starts_without_old_pictures(tmp_path: Path) -> None:
    await filmed(WithTools, tmp_path)
    assert pictures(tmp_path)
    await filmed(WithTools, tmp_path, film=False)
    assert not pictures(tmp_path)
