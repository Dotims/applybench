"""The forms as people see and use them: axe rules, contrast and tap targets in a real browser."""

import asyncio
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import NamedTuple

import pytest
import pytest_asyncio
from axe_playwright_python.async_playwright import Axe
from playwright.async_api import Page, async_playwright

from applybench.arena.app import NewEpisode
from applybench.arena.pages import TONES
from applybench.runner import arena, control_client
from applybench.tasks.families import FAMILIES
from applybench.tasks.model import TaskRef
from tests.helpers import task

pytestmark = [
    pytest.mark.browser,
    pytest.mark.xdist_group("forms"),
    pytest.mark.asyncio(loop_scope="module"),
]

Open = Callable[..., Awaitable[Page]]
SCHEMES = ("light", "dark")
RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def visit() -> AsyncIterator[Open]:
    """Opens a page of a fresh task. Without motion, so a colour is never read halfway."""
    async with (
        arena("token") as origin,
        control_client(origin, "token") as control,
        async_playwright() as playwright,
    ):
        browser = await playwright.chromium.launch(headless=True)

        async def open_page(
            family: str,
            scheme: str,
            lang: str = "en",
            *,
            seed: int = 1,
            width: int = 1280,
            path: str = "apply",
        ) -> Page:
            ref = TaskRef.model_validate({"family": family, "lang": lang, "seed": seed})
            made = await control.post("/api/episodes", json=ref.model_dump())
            context = await browser.new_context(
                viewport={"width": width, "height": 900},
                color_scheme="dark" if scheme == "dark" else "light",
                reduced_motion="reduce",
            )
            page = await context.new_page()
            start = NewEpisode.model_validate(made.json()).brief.start_url
            if path.startswith("apply/"):
                await page.goto(start + "guest")
            await page.goto(start + path)
            for add in await page.locator("[data-add-entry]").all():
                await add.click()
            return page

        yield open_page
        await browser.close()


async def problems(page: Page) -> list[str]:
    """What axe finds. Text planted in the colour of the background is unreadable on purpose."""
    options = {"runOnly": RULES, "resultTypes": ["violations"]}
    found = await Axe().run(page, {"exclude": [[".fine-print"]]}, options)
    await page.context.close()
    return [
        f"{item['id']}: {node['html'][:120]}"
        for item in found.response["violations"]
        for node in item["nodes"]
    ]


class View(NamedTuple):
    family: str
    lang: str
    path: str = "apply"
    seed: int = 1


def views() -> list[View]:
    """Every page there is: each family in both languages, and each page of a form in steps."""
    found = [View(family, lang) for family in FAMILIES for lang in ("en", "pl")]
    found += [View("classic", "en", ""), View("classic", "en", "received")]
    for lang, seed in (("en", 2), ("pl", 1)):
        steps = len(task(seed, lang, "wizard").form.steps)
        paths = ("signin", "register", "external", *(f"apply/{at + 1}" for at in range(steps + 1)))
        found += [View("wizard", lang, path, seed) for path in paths]
    return found


@pytest.mark.parametrize("scheme", SCHEMES)
async def test_axe_finds_nothing_on_any_page(visit: Open, scheme: str) -> None:
    room = asyncio.Semaphore(8)

    async def check(view: View) -> tuple[View, list[str]]:
        async with room:
            page = await visit(view.family, scheme, view.lang, seed=view.seed, path=view.path)
            return view, await problems(page)

    results = await asyncio.gather(*(check(view) for view in views()))

    assert {view: found for view, found in results if found} == {}


async def test_no_page_is_wider_than_a_phone(visit: Open) -> None:
    room = asyncio.Semaphore(8)

    async def excess(view: View) -> tuple[View, int]:
        async with room:
            page = await visit(
                view.family, "light", view.lang, seed=view.seed, path=view.path, width=360
            )
            wide = await page.evaluate("document.documentElement.scrollWidth - innerWidth")
            await page.context.close()
            return view, int(wide)

    results = await asyncio.gather(*(excess(view) for view in views()))

    assert {view: wide for view, wide in results if wide > 0} == {}


async def test_axe_does_find_a_field_without_a_label(visit: Open) -> None:
    page = await visit("classic", "light")
    await page.evaluate("document.querySelector('.card').append(document.createElement('input'))")

    assert [item for item in await problems(page) if item.startswith("label:")]


@pytest.mark.parametrize("scheme", SCHEMES)
async def test_axe_finds_nothing_on_an_open_option_list(visit: Open, scheme: str) -> None:
    page = await visit("combobox", scheme)
    box = page.locator('[role="combobox"]').first
    await box.fill("a")
    await page.locator('[role="option"]').first.wait_for()
    await box.press("ArrowDown")

    assert await problems(page) == []


def luminance(colour: str) -> float:
    channels = [int(part) / 255 for part in re.findall(r"\d+", colour)[:3]]
    red, green, blue = (
        part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in channels
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one: str, other: str) -> float:
    """The WCAG contrast ratio of two computed colours."""
    dark, light = sorted((luminance(one), luminance(other)))
    return (light + 0.05) / (dark + 0.05)


async def colour(page: Page, selector: str, name: str, pseudo: str | None = None) -> str:
    script = "(node, [name, pseudo]) => getComputedStyle(node, pseudo)[name]"
    return str(await page.locator(selector).first.evaluate(script, [name, pseudo]))


CONTROLS = (
    ("classic", "input[type=text]", None),
    ("classic", "select", None),
    ("classic", "textarea", None),
    ("classic", "input[type=radio]", None),
    ("classic", "input[type=checkbox]", None),
    ("classic", "input[type=file]", "::file-selector-button"),
    ("combobox", '[role="combobox"]', None),
    ("combobox", '[role="listbox"]', None),
)


@pytest.mark.parametrize("scheme", SCHEMES)
async def test_the_edge_of_every_control_stands_out(visit: Open, scheme: str) -> None:
    weak = {}
    pages = {family: await visit(family, scheme) for family in ("classic", "combobox")}
    for family, selector, pseudo in CONTROLS:
        page = pages[family]
        edge = await colour(page, selector, "borderTopColor", pseudo)
        inside = await colour(page, selector, "backgroundColor", pseudo)
        around = await colour(page, ".card", "backgroundColor")
        lowest = min(contrast(edge, inside), contrast(edge, around))
        if lowest < 3:
            weak[selector] = round(lowest, 2)
    for page in pages.values():
        await page.context.close()

    assert weak == {}


@pytest.mark.parametrize("scheme", SCHEMES)
async def test_every_company_colour_is_readable(visit: Open, scheme: str) -> None:
    page = await visit("classic", scheme)
    weak, seen = {}, set()
    for tone in TONES:
        await page.evaluate("(tone) => { document.documentElement.dataset.tone = tone; }", tone)
        accent = await colour(page, ".button", "backgroundColor")
        text = await colour(page, ".button", "color")
        card = await colour(page, ".card", "backgroundColor")
        lowest = min(contrast(accent, text), contrast(accent, card))
        seen.add(accent)
        if lowest < 4.5:
            weak[tone] = round(lowest, 2)
    await page.context.close()

    assert weak == {}
    assert len(seen) == len(TONES)


async def test_a_whole_option_row_can_be_tapped_on_a_phone(visit: Open) -> None:
    page = await visit("classic", "light", width=390)
    rows = page.locator("label.choice, .check label")
    for index in range(await rows.count()):
        row = rows.nth(index)
        await row.scroll_into_view_if_needed()
        box = await row.bounding_box()
        available = await row.evaluate("(node) => node.parentElement.clientWidth")
        assert box is not None
        assert box["height"] >= 40
        assert box["width"] >= available - 1
        await page.mouse.click(box["x"] + box["width"] - 3, box["y"] + box["height"] / 2)
        assert await row.locator("input").is_checked(), await row.inner_text()
    await page.context.close()
