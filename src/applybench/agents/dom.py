"""Reads the form the way a browser extension would: controls with their visible labels."""

from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from playwright.async_api import Frame, Page

# A form can be the page itself or sit in a frame on it. Both answer to the same calls.
Place = Page | Frame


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


def named(name: str) -> str:
    """The control itself. A web component around it can carry the same name."""
    return f':is(input, select, textarea)[name="{name}"]'


async def place_of_form(page: Page) -> Place:
    frame = await page.query_selector("iframe")
    inside = await frame.content_frame() if frame else None
    if inside is None:
        return page
    await inside.wait_for_load_state()
    return inside


async def scan(place: Place) -> list[Control]:
    controls: list[Control] = await place.evaluate(_SCAN)
    return controls


async def set_control(place: Place, control: Control, value: str | bool) -> None:
    by_name = named(control["name"])
    match control["type"]:
        case "select":
            await place.select_option(by_name, value=str(value), force=True)
        case "radio":
            await place.check(f'{by_name}[value="{value}"]', force=True)
        case "buttons":
            await press(place, control["name"], str(value))
        case "checkbox":
            await place.set_checked(by_name, bool(value), force=True)
        case "combobox":
            # Types into the search box and moves on: nothing is picked from the list.
            await place.fill(f'[role="combobox"][data-field="{control["name"]}"]', str(value))
        case "month":
            await set_month(place, control["name"], str(value))
        case "phone":
            # Types the number as it stands and does not look at the list of country codes.
            await place.fill(f"{_widget('phone', control['name'])} input[type=tel]", str(value))
        case _:
            await place.fill(by_name, str(value), force=True)


def _widget(kind: str, name: str) -> str:
    return f'[data-{kind}]:has(input[name="{name}"])'


async def press(place: Place, name: str, value: str) -> None:
    button = place.locator(f'{_widget("buttons", name)} button[value="{value}"]')
    # Pressing a chosen button once more takes the answer back.
    if await button.get_attribute("aria-pressed") != "true":
        await button.click()


async def set_phone(place: Place, name: str, country: str, number: str) -> None:
    """`country` is an ISO code. The number may start with its country code, which is dropped."""
    widget = place.locator(_widget("phone", name))
    code = widget.locator("select")
    await code.select_option(country)
    dial = await code.locator("option:checked").get_attribute("data-dial")
    await widget.locator("input[type=tel]").fill(number.removeprefix(dial or "").strip())


async def upload_file(place: Place, name: str, path: str) -> None:
    state = place.locator(f'[data-state-for="{name}"]')
    # A file can be set without a look at its field, but then no picture shows it.
    await state.evaluate("(it) => it.scrollIntoView({ block: 'center' })")
    await place.set_input_files(f'input[type=file][data-field="{name}"]', path)
    await place.locator(f'[data-state-for="{name}"]:not(:empty)').wait_for()
    # A form that reads the resume writes over the other fields until it is done.
    await place.locator('[data-reading="busy"]').wait_for(state="detached")


async def set_month(place: Place, name: str, value: str) -> None:
    """`value` is a year and a month, such as 2024-08."""
    year, month = value.split("-")
    box = place.locator(f'[data-month="{name}"]')
    # A ticked "I currently work here" takes the end date away.
    if await box.is_visible():
        await box.locator("select").select_option(month)
        await box.locator("input[inputmode]").fill(year)


async def next_step(place: Place) -> bool:
    """Go to the next step of the form, or return False when there is none.

    Some forms stop at empty required fields and offer to go on without them.
    """
    onward = place.locator("button.button[data-go]")
    if not await onward.count():
        return False
    before = place.url
    await onward.click()
    await place.wait_for_function(_WENT_ON_OR_STOPPED, arg=before)
    if place.url == before:
        await place.locator("#incomplete [data-go]").click()
    await place.wait_for_url(lambda url: url != before)
    return True
