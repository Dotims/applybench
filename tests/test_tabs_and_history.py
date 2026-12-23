"""One application in several tabs, or visited again with the Back button."""

from pathlib import Path

import pytest
from playwright.async_api import Locator, Page, expect

from applybench.agents.dom import Place, named, place_of_form
from applybench.tasks.model import Task
from tests.driving import drive, held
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
    async def write(page: Page, name: str, *, offers: bool) -> None:
        place = await place_of_form(page)
        await control(place, subject, "given_name").fill(name)
        await control(place, subject, "consent_marketing").set_checked(offers)

    async def work(page: Page, base: str) -> None:
        await write(page, "First", offers=True)
        await page.goto(base)
        await page.goto(base + "apply")
        await write(page, "Second", offers=False)
        await page.wait_for_timeout(300)
        await page.go_back()
        await page.go_back()
        place = await place_of_form(page)
        await expect(control(place, subject, "given_name")).to_have_value("Second")
        await page.wait_for_timeout(500)

    result = await drive(subject.ref, work, tmp_path)

    assert held(result)["given_name"] == "Second"
    assert held(result)["consent_marketing"] is False
    assert result.verdict.clean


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
