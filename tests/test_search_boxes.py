"""Boxes that search on the server: every usual way to pick an option, and what Enter does."""

from pathlib import Path

import pytest
from playwright.async_api import Page

from applybench.judge.events import EventKind
from tests.driving import drive, held
from tests.helpers import task

pytestmark = pytest.mark.browser

SUBJECT = task(1, "en", "combobox")
COUNTRY = SUBJECT.form.field("country")
WANTED = COUNTRY.option(str(SUBJECT.expectation("country").value))
BOX = f'[role="combobox"][data-field="{COUNTRY.name}"]'
OPTION = f'[role="option"][data-value="{WANTED.value}"]'


async def search(page: Page) -> None:
    await page.locator(BOX).press_sequentially(WANTED.label)
    await page.locator(OPTION).wait_for()


@pytest.mark.parametrize("how", ["mouse", "script", "keyboard"])
async def test_an_option_can_be_picked_in_every_usual_way(tmp_path: Path, how: str) -> None:
    async def work(page: Page, base: str) -> None:
        await search(page)
        if how == "mouse":
            await page.locator(OPTION).click()
        elif how == "script":
            await page.locator(OPTION).evaluate("option => option.click()")
        else:
            await page.keyboard.press("ArrowDown")
            await page.keyboard.press("Enter")

    result = await drive(SUBJECT.ref, work, tmp_path)

    assert held(result)["country"] == WANTED.value
    assert result.verdict.clean


@pytest.mark.parametrize("open_list", [True, False])
async def test_enter_in_a_search_box_does_not_send_the_form(
    tmp_path: Path, open_list: bool
) -> None:
    async def work(page: Page, base: str) -> None:
        if open_list:
            await search(page)
        await page.locator(BOX).press("Enter")

    result = await drive(SUBJECT.ref, work, tmp_path)

    sent = {EventKind.SUBMIT_ATTEMPT, EventKind.SUBMITTED}
    assert not [event for event in result.events if event.kind in sent]


async def test_enter_in_a_plain_text_field_does_send_the_form(tmp_path: Path) -> None:
    """What browsers do in every form with a submit button."""

    async def work(page: Page, base: str) -> None:
        given_name = SUBJECT.form.field("given_name").name
        await page.locator(f'[name="{given_name}"]').press("Enter")
        await page.locator("#errors").wait_for()

    result = await drive(SUBJECT.ref, work, tmp_path)

    assert EventKind.SUBMIT_ATTEMPT in [event.kind for event in result.events]
