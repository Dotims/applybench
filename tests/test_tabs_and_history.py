"""One application in several tabs, or visited again with the Back button."""

import asyncio
from pathlib import Path

import pytest
from playwright.async_api import Locator, Page, Route, expect

from applybench.agents.dom import Place, named, place_of_form
from applybench.tasks.model import Task
from tests.driving import drive, held, on_record
from tests.helpers import components, name_of, task

pytestmark = pytest.mark.browser


def control(place: Place, subject: Task, key: str) -> Locator:
    return place.locator(named(name_of(subject, key)))


@pytest.mark.parametrize(
    "subject",
    [
        task(1, "en", "classic"),
        components("en", late=False, framed=False),
        components("en", late=True, framed=False),
        components("en", late=False, framed=True),
    ],
    ids=["classic", "components", "late", "framed"],
)
async def test_the_back_button_does_not_bring_old_answers_back(
    tmp_path: Path, subject: Task
) -> None:
    first_name, consent = name_of(subject, "given_name"), name_of(subject, "consent_marketing")

    async def write(page: Page, name: str, *, offers: bool) -> None:
        place = await place_of_form(page)
        async with on_record(page, first_name, name), on_record(page, consent, offers):
            await control(place, subject, "given_name").fill(name)
            await control(place, subject, "consent_marketing").set_checked(offers)

    async def work(page: Page, base: str) -> None:
        await write(page, "First", offers=True)
        await page.goto(base)
        await page.goto(base + "apply")
        await write(page, "Second", offers=False)
        await page.go_back()
        await page.go_back()
        place = await place_of_form(page)
        await expect(control(place, subject, "given_name")).to_have_value("Second")
        await page.wait_for_timeout(500)

    result = await drive(subject.ref, work, tmp_path)

    assert held(result)["given_name"] == "Second"
    assert held(result)["consent_marketing"] is False
    assert result.verdict.clean


async def test_a_report_that_a_reload_overtook_does_not_come_back(tmp_path: Path) -> None:
    """The page does not wait for its reports, so on a slow machine it can be asked for again
    before the last of them arrived."""
    subject = task(1, "en", "classic")
    city = name_of(subject, "city")
    seen, arrived = asyncio.Event(), asyncio.Event()

    async def hold_back(route: Route) -> None:
        reports = route.request.post_data_json or []
        if (city, "Too late") in [(it.get("field"), it.get("value")) for it in reports]:
            await seen.wait()
            # The page that sent it is gone and cannot say when the server has it.
            await route.fetch()
            arrived.set()
        else:
            await route.continue_()

    async def work(page: Page, base: str) -> None:
        await page.route("**/events", hold_back)
        await control(page, subject, "city").fill("Too late")
        async with on_record(page, city, ""):
            await page.reload()
        await expect(control(page, subject, "city")).to_have_value("")
        seen.set()
        await asyncio.wait_for(arrived.wait(), 10)

    result = await drive(subject.ref, work, tmp_path)

    late = next(event for event in result.events if event.value == "Too late")
    after = [event for event in result.events if event.seq < late.seq and event.load == 2]
    assert after, "the report was not late"
    assert held(result)["city"] == ""


@pytest.mark.parametrize("late", [True, False])
async def test_the_tab_typed_in_last_wins(tmp_path: Path, late: bool) -> None:
    subject = components("en", late=late, framed=False)

    async def work(page: Page, base: str) -> None:
        # The focus stays in the first tab's field, so a late form has not taken the text yet.
        await control(page, subject, "given_name").press_sequentially("Older")
        second = await page.context.new_page()
        await second.goto(base + "apply")
        await control(second, subject, "given_name").fill("Newer")
        await control(second, subject, "given_name").press("Tab")

    assert held(await drive(subject.ref, work, tmp_path))["given_name"] == "Newer"
