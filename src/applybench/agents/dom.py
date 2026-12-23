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
        case _:
            await page.fill(by_name, str(value), force=True)


async def upload_file(page: Page, control: Control, path: str) -> None:
    await page.set_input_files(f'input[type=file][data-field="{control["name"]}"]', path)
    await page.locator(f'[data-state-for="{control["name"]}"]:not(:empty)').wait_for()
