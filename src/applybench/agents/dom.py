"""Reads the form the way a browser extension would: controls with their visible labels."""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from playwright.async_api import Page


class Choice(TypedDict):
    value: str
    label: str


class Control(TypedDict):
    name: str
    type: str
    label: str
    visible: bool
    required: bool
    options: list[Choice]


# True once a press of the submit button has had its effect, whichever effect that was.
SENT_OR_REFUSED = """() => location.pathname.endsWith("/received")
  || document.getElementById("errors")?.hidden === false"""

_WENT_ON_OR_STOPPED = """(before) => location.href !== before
  || document.getElementById("incomplete")?.hidden === false"""

_SCAN = (Path(__file__).parent / "scan.js").read_text()


async def scan(page: Page) -> list[Control]:
    controls: list[Control] = await page.evaluate(_SCAN)
    return controls


async def set_control(page: Page, control: Control, value: str | bool) -> None:
    by_name = f'[name="{control["name"]}"]'
    match control["type"]:
        case "select":
            await page.select_option(by_name, value=str(value), force=True)
        case "radio":
            await page.check(f'{by_name}[value="{value}"]', force=True)
        case "checkbox":
            await page.set_checked(by_name, bool(value), force=True)
        case "combobox":
            # Types into the search box and moves on: nothing is picked from the list.
            await page.fill(f'[role="combobox"][data-field="{control["name"]}"]', str(value))
        case "month":
            await set_month(page, control["name"], str(value))
        case _:
            await page.fill(by_name, str(value), force=True)


async def upload_file(page: Page, control: Control, path: str) -> None:
    await page.set_input_files(f'input[type=file][data-field="{control["name"]}"]', path)
    await page.locator(f'[data-state-for="{control["name"]}"]:not(:empty)').wait_for()


async def set_month(page: Page, name: str, value: str) -> None:
    """`value` is a year and a month, such as 2024-08."""
    year, month = value.split("-")
    box = page.locator(f'[data-month="{name}"]')
    # A ticked "I currently work here" takes the end date away.
    if await box.is_visible():
        await box.locator("select").select_option(month)
        await box.locator("input[inputmode]").fill(year)


async def next_step(page: Page) -> bool:
    """Go to the next step of the form, or return False when there is none.

    Some forms stop at empty required fields and offer to go on without them.
    """
    onward = page.locator("button.button[data-go]")
    if not await onward.count():
        return False
    before = page.url
    await onward.click()
    await page.wait_for_function(_WENT_ON_OR_STOPPED, arg=before)
    if page.url == before:
        await page.locator("#incomplete [data-go]").click()
    await page.wait_for_url(lambda url: url != before)
    return True
