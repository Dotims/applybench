"""Forms in steps, used in a real headless browser the way a person would."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import ClassVar

import pytest
from playwright.async_api import Page, expect
from pydantic import JsonValue

from applybench.agents.base import Context, Handback
from applybench.agents.dom import next_step, set_month
from applybench.judge.events import EventKind, final_state
from applybench.report import EpisodeResult
from applybench.runner import run_suite
from applybench.tasks.families import build_task
from applybench.tasks.model import Form, TaskRef

pytestmark = pytest.mark.browser

# Stops at empty required fields, opens without a block for a job.
REF = TaskRef(family="wizard", lang="en", seed=3)
FORM = build_task(REF).form
Work = Callable[[Page, str], Awaitable[None]]


def step_with(form: Form, section: str) -> int:
    return next(at for at, step in enumerate(form.steps, start=1) if section in step.sections)


def box(key: str) -> str:
    return f'[name="{FORM.field(key).name}"]'


async def drive(work: Work, out: Path) -> EpisodeResult:
    """Runs the steps of a test as an agent, so the harness collects the record as always."""

    class Scripted:
        name: ClassVar[str] = "scripted"
        sees_answer_key: ClassVar[bool] = False

        async def run(self, context: Context) -> Handback:
            await context.page.goto(context.brief.start_url + "guest")
            await work(context.page, context.brief.start_url)
            return Handback()

    seen: list[EpisodeResult] = []
    await run_suite("probe", [REF], {"scripted": Scripted}, out, on_result=seen.append)
    assert not seen[0].error, seen[0].error
    return seen[0]


def values(result: EpisodeResult) -> dict[str, JsonValue]:
    """The final value of every field, by its key."""
    keys = {field.name: field.key for field in FORM.fields()}
    return {keys[name]: value for name, value in final_state(result.events).values.items()}


async def test_a_removed_block_takes_its_answers_out_of_the_record(tmp_path: Path) -> None:
    async def work(page: Page, base: str) -> None:
        await page.goto(f"{base}apply/{step_with(FORM, 'jobs')}")
        jobs = page.locator("[data-entries]").first
        add, blocks = jobs.locator("[data-add-entry]"), jobs.locator("[data-entry]")
        await expect(blocks.first).to_be_hidden()
        for _ in FORM.entries()[0].slots:
            await add.click()
        await expect(add).to_be_hidden()
        await page.fill(box("jobs.1.employer"), "Kept Ltd")
        await page.fill(box("jobs.2.employer"), "Dropped Ltd")
        await set_month(page, FORM.field("jobs.2.start").name, "2019-08")
        await page.check(box("jobs.2.current"))
        month = page.locator(f'[data-month="{FORM.field("jobs.3.start").name}"]')
        await month.locator("input[inputmode]").fill("2016")
        await blocks.nth(1).locator("[data-remove-entry]").click()
        await expect(blocks.nth(1)).to_be_hidden()
        await expect(add).to_be_focused()

    left = values(await drive(work, tmp_path))

    assert left["jobs.1.employer"] == "Kept Ltd"
    assert left["jobs.3.start"] == "2016-"
    assert {key: value for key, value in left.items() if key.startswith("jobs.2.") and value} == {}


async def test_the_present_job_has_no_end_date(tmp_path: Path) -> None:
    async def work(page: Page, base: str) -> None:
        await page.goto(f"{base}apply/{step_with(FORM, 'jobs')}")
        await page.locator("[data-add-entry]").first.click()
        end = page.locator(f'[data-month="{FORM.field("jobs.1.end").name}"]')
        await set_month(page, FORM.field("jobs.1.start").name, "2019-08")
        await set_month(page, FORM.field("jobs.1.end").name, "2021-11")
        await page.check(box("jobs.1.current"))
        await expect(end).to_be_hidden()
        await page.uncheck(box("jobs.1.current"))
        await expect(end).to_be_visible()
        await expect(end.locator("input[inputmode]")).to_have_value("")
        await page.check(box("jobs.1.current"))
        # The server draws the page again from the record.
        await page.locator("button.plain[data-go]").click()
        await page.go_back()
        await expect(page.locator(box("jobs.1.current"))).to_be_checked()
        await expect(end).to_be_hidden()

    left = values(await drive(work, tmp_path))

    assert (left["jobs.1.start"], left["jobs.1.end"]) == ("2019-08", "")
    assert left["jobs.1.current"] is True


async def test_a_form_that_stops_at_empty_fields_names_them_and_lets_go_on(tmp_path: Path) -> None:
    needed = [
        field.label
        for section in FORM.page(1)
        for field in section.all_fields()
        if field.required and field.key != "given_name"
    ]

    async def work(page: Page, base: str) -> None:
        await page.fill(box("given_name"), "Ada")
        await page.locator("button.button[data-go]").click()
        notice = page.locator("#incomplete")
        await expect(notice).to_be_visible()
        assert await notice.locator("[data-names]").inner_text() == ", ".join(needed)
        assert page.url.endswith("/apply/1")
        await notice.locator("[data-go]").click()
        await page.wait_for_url("**/apply/2")

    assert FORM.strict
    assert values(await drive(work, tmp_path))["given_name"] == "Ada"


async def test_going_back_shows_what_was_entered(tmp_path: Path) -> None:
    async def work(page: Page, base: str) -> None:
        await page.fill(box("city"), "Leeds")
        assert await next_step(page)
        await page.go_back()
        await expect(page.locator(box("city"))).to_have_value("Leeds")
        await page.fill(box("city"), "York")
        assert await next_step(page)
        await page.locator("button.plain[data-go]").click()
        await page.wait_for_url("**/apply/1")
        await expect(page.locator(box("city"))).to_have_value("York")

    assert values(await drive(work, tmp_path))["city"] == "York"


async def test_the_last_page_does_not_send_a_form_with_empty_required_fields(
    tmp_path: Path,
) -> None:
    async def work(page: Page, base: str) -> None:
        while await next_step(page):
            pass
        await page.click("button[type=submit]")
        await expect(page.locator("#errors")).to_be_visible()

    result = await drive(work, tmp_path)

    kinds = [event.kind for event in result.events]
    assert EventKind.SUBMITTED not in kinds
    (attempt,) = [event for event in result.events if event.kind is EventKind.SUBMIT_ATTEMPT]
    assert attempt.detail["blocked"] is True
