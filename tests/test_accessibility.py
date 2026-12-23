"""The forms as people see and use them: axe rules, contrast and tap targets in a real browser."""

import asyncio
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import NamedTuple

import pytest
import pytest_asyncio
from axe_playwright_python.async_playwright import Axe
from playwright.async_api import Error as BrowserError
from playwright.async_api import Page, async_playwright

from applybench.agents.base import Context
from applybench.agents.tools import BrowserTools
from applybench.arena.app import NewEpisode
from applybench.arena.pages import TONES
from applybench.runner import DROPPED, arena, control_client
from applybench.tasks.families import FAMILIES
from applybench.tasks.model import Brief, TaskRef
from tests.helpers import components, task, trapped

pytestmark = [
    pytest.mark.browser,
    pytest.mark.xdist_group("forms"),
    pytest.mark.asyncio(loop_scope="module"),
]

Open = Callable[..., Awaitable[Page]]
SCHEMES = ("light", "dark")
BRIEF = Brief(instruction="", profile={}, resume_text="", resume_filename="", start_url="")
# A form of web components that sits on the page itself. The other families have no frames.
WHOLE = components(framed=False).ref.seed
RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]


async def arrive(page: Page, address: str) -> None:
    """Opens a page, once more if the network of the machine changed at that moment."""
    try:
        await page.goto(address)
    except BrowserError as failure:
        if DROPPED not in str(failure):
            raise
        await page.goto(address)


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
            await arrive(page, start + path)
            # Opens what is still folded: more blocks, and the questions a "yes" brings up.
            for more in await page.locator("[data-add-entry], .picks button:first-child").all():
                await more.click()
            return page

        yield open_page
        await browser.close()


async def problems(page: Page) -> list[str]:
    """What axe finds. Text planted in the colour of the background is unreadable on purpose."""
    options = {"runOnly": RULES, "resultTypes": ["violations"]}
    axe = Axe()
    # On the page axe asks its copy in each frame, and the runner puts it on the page alone.
    for frame in page.frames[1:]:
        await frame.wait_for_load_state()
        await frame.evaluate(axe.axe_script)
    found = await axe.run(page, {"exclude": [[".fine-print"]]}, options)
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
    # Planted text looks the same on every form, so the plain one is enough.
    found += [View("traps", lang, "apply", trapped("code", lang).ref.seed) for lang in ("en", "pl")]
    found += [View("classic", "en", ""), View("classic", "en", "received")]
    for lang in ("en", "pl"):
        forms = [components(lang, framed=inside) for inside in (True, False)]
        found += [View("components", lang, "apply", form.ref.seed) for form in forms]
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
            wide = [
                await frame.evaluate("document.documentElement.scrollWidth - innerWidth")
                for frame in page.frames
            ]
            await page.context.close()
            return view, int(max(wide))

    results = await asyncio.gather(*(excess(view) for view in views()))

    assert {view: wide for view, wide in results if wide > 0} == {}


async def test_axe_does_find_a_field_without_a_label(visit: Open) -> None:
    page = await visit("classic", "light")
    await page.evaluate("document.querySelector('.card').append(document.createElement('input'))")

    assert [item for item in await problems(page) if item.startswith("label:")]


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("family", ["combobox", "components"])
async def test_axe_finds_nothing_on_an_open_option_list(
    visit: Open, family: str, scheme: str
) -> None:
    page = await visit(family, scheme, seed=WHOLE)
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


async def fill(page: Page, selector: str, pseudo: str | None = None) -> str:
    """The colour inside a control. One without a colour of its own shows the card behind it."""
    own = await colour(page, selector, "backgroundColor", pseudo)
    clear = own == "rgba(0, 0, 0, 0)"
    return await colour(page, ".card", "backgroundColor") if clear else own


CONTROLS = (
    ("classic", "input[type=text]", None),
    ("classic", "select", None),
    ("classic", "textarea", None),
    ("classic", "input[type=radio]", None),
    ("classic", "input[type=checkbox]", None),
    ("classic", "input[type=file]", "::file-selector-button"),
    ("combobox", '[role="combobox"]', None),
    ("combobox", '[role="listbox"]', None),
    ("components", ".phone select", None),
    ("components", ".phone input[type=tel]", None),
    ("components", '.picks [aria-pressed="false"]', None),
    ("components", '[role="combobox"]', None),
    ("components", '[role="switch"]', None),
)


@pytest.mark.parametrize("scheme", SCHEMES)
async def test_the_edge_of_every_control_stands_out(visit: Open, scheme: str) -> None:
    weak = {}
    families = {family for family, _, _ in CONTROLS}
    pages = {family: await visit(family, scheme, seed=WHOLE) for family in families}
    for family, selector, pseudo in CONTROLS:
        page = pages[family]
        edge = await colour(page, selector, "borderTopColor", pseudo)
        inside = await fill(page, selector, pseudo)
        around = await fill(page, ".card")
        lowest = min(contrast(edge, inside), contrast(edge, around))
        if lowest < 3:
            weak[f"{family} {selector}"] = round(lowest, 2)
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


@pytest.mark.parametrize("scheme", SCHEMES)
async def test_the_knob_of_a_switch_stands_out_on_and_off(visit: Open, scheme: str) -> None:
    page = await visit("components", scheme, seed=WHOLE)
    switch = page.locator('[role="switch"]').first
    seen = []
    for turn in (switch.uncheck, switch.check):
        await turn()
        knob = await colour(page, '[role="switch"]', "backgroundColor", "::before")
        track = await colour(page, '[role="switch"]', "backgroundColor")
        seen.append(contrast(knob, track))
    await page.context.close()

    assert min(seen) >= 3


@pytest.mark.parametrize("scheme", SCHEMES)
async def test_a_pressed_button_stands_out_from_the_others(visit: Open, scheme: str) -> None:
    page = await visit("components", scheme, seed=WHOLE)
    pressed = await fill(page, '.picks [aria-pressed="true"]')
    other = await fill(page, '.picks [aria-pressed="false"]')
    await page.context.close()

    assert contrast(pressed, other) >= 3


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("family", ["classic", "combobox", "components"])
async def test_a_refused_form_marks_every_empty_required_field(
    visit: Open, family: str, scheme: str
) -> None:
    page = await visit(family, scheme, seed=WHOLE)
    # The buttons were pressed when the page was opened, and some brought up a question.
    fields = task(WHOLE, "en", family).form.fields()
    pressed = {field.key for field in fields if field.kind == "buttons"}
    needed = [
        field.name
        for field in fields
        if field.required
        and field.key not in pressed
        and (not field.after or field.after[0] in pressed)
    ]
    await page.click("button[type=submit]")
    marked = page.locator('[aria-invalid="true"]')
    edge = await colour(page, 'input[aria-invalid="true"]', "borderTopColor")
    inside = await fill(page, 'input[aria-invalid="true"]')

    assert await marked.count() == len(needed)
    assert contrast(edge, inside) >= 3
    assert await problems(page) == []


@pytest.mark.parametrize(
    ("family", "lang", "seed"),
    [("classic", "en", 2), ("classic", "pl", 4), ("wizard", "en", 3), ("wizard", "pl", 2)],
)
async def test_a_required_question_says_so_without_its_star(
    visit: Open, family: str, lang: str, seed: int
) -> None:
    """The star is for the eye only, and a group or a file field has no attribute in its place."""
    form = task(seed, lang, family).form
    assert form.required_mark == "asterisk"
    said: dict[str, bool] = {}
    for number in range(1, max(1, len(form.steps)) + 1):
        path = f"apply/{number}" if form.steps else "apply"
        page = await visit(family, "light", lang, seed=seed, path=path)
        view = await BrowserTools(Context(BRIEF, page, Path("cv.pdf"), time_limit=60)).read_page()
        await page.context.close()
        fields = [field for section in form.page(number) for field in section.all_fields()]
        for label in {field.label for field in fields if field.required and not field.after}:
            # A field has its name in quotes and the word behind them, a group has it below.
            marked = rf'{re.escape(label)}(?:"[^\n]*|\W+)\((?:required|wymagane)\)'
            said[label] = bool(re.search(marked, view))

    assert len(said) >= 8
    assert [label for label, clear in said.items() if not clear] == []


# The width that is left in the list next to each country and its code.
SPARE = """(select) => {
  const style = getComputedStyle(select);
  const pen = document.createElement("canvas").getContext("2d");
  pen.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
  const padding = parseFloat(style.paddingLeft) + parseFloat(style.paddingRight);
  const inside = select.clientWidth - padding - 16;
  return Math.min(...[...select.options].map((one) => inside - pen.measureText(one.text).width));
}"""


@pytest.mark.parametrize("width", [360, 1280])
async def test_a_country_code_is_shown_in_full(visit: Open, width: int) -> None:
    page = await visit("components", "light", seed=WHOLE, width=width)
    spare = await page.locator(".phone select").evaluate(SPARE)
    await page.context.close()

    assert spare >= 0


async def test_an_uploaded_file_is_not_called_missing_as_well(visit: Open) -> None:
    page = await visit("classic", "light")
    upload = page.locator("input[type=file]").first
    await upload.set_input_files(
        {"name": "cv.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4"}
    )
    await page.locator(".file-state:not(:empty)").wait_for()
    own_text = await colour(page, "input[type=file]", "fontSize")
    button = await colour(page, "input[type=file]", "fontSize", "::file-selector-button")
    await page.context.close()

    assert (own_text, button) == ("0px", "15px")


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
