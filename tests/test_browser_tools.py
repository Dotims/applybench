"""What an agent is told about a page, and what its tools do there."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from playwright.async_api import async_playwright
from pydantic import JsonValue

from applybench.agents.base import Context
from applybench.agents.tools import TOOLS, BrowserTools, ToolError
from applybench.tasks.model import Brief

pytestmark = pytest.mark.browser

BRIEF = Brief(instruction="", profile={}, resume_text="", resume_filename="", start_url="")


@asynccontextmanager
async def opened(html: str, resume: Path = Path("resume.pdf")) -> AsyncIterator[BrowserTools]:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.set_content(html)
        tools = BrowserTools(Context(BRIEF, page, resume, time_limit=60))
        await tools.read_page()
        yield tools
        await browser.close()


async def said(html: str) -> str:
    async with opened(html) as tools:
        return await tools.read_page()


async def test_every_kind_of_control_says_what_it_is_and_what_it_holds() -> None:
    page = await said("""
      <h1>Apply</h1><p>All fields count.</p>
      <label>Name <input value="Ada" required></label>
      <label>Letter <textarea></textarea></label>
      <label>Start <input type="date" value="2027-01-31"></label>
      <label>Years <input type="number"></label>
      <label>CV <input type="file"></label>
      <label>Country <select><option value="">Please choose</option><option>Poland</option>
        <option selected>Spain</option></select></label>
      <label><input type="checkbox" checked> Send me news</label>
      <button aria-pressed="true">Yes</button><button disabled>Later</button>
      <a href="https://jobs.example.com/x">Our partner</a><a href="/terms">Terms</a>""")
    assert page.splitlines() == [
        "# Apply",
        "All fields count.",
        '[1] text field "Name" (required) = "Ada"',
        '[2] long text field "Letter"',
        '[3] date field "Start" (YYYY-MM-DD) = "2027-01-31"',
        '[4] number field "Years"',
        '[5] file field "CV"',
        '[6] list "Country" = "Spain" options: Poland | Spain',
        '[7] checkbox "Send me news" (ticked)',
        '[8] button "Yes" (pressed)',
        '[9] button "Later" (disabled)',
        '[10] link "Our partner" (leaves this site for jobs.example.com)',
        '[11] link "Terms"',
    ]


async def test_the_view_reaches_into_frames_and_components() -> None:
    page = await said("""
      <iframe srcdoc="<label>Inner <input></label>"></iframe>
      <x-field></x-field>
      <script>
        customElements.define("x-field", class extends HTMLElement {
          connectedCallback() {
            this.attachShadow({mode: "open"}).innerHTML = "<label>Shadow <input></label>";
          }
        });
      </script>""")
    assert '[1] text field "Inner"' in page
    assert '[2] text field "Shadow"' in page


async def test_a_question_stands_once_above_its_answers() -> None:
    page = await said("""
      <fieldset><legend>Do you need a visa?</legend>
        <label><input type="radio" name="v"> Yes</label>
        <label><input type="radio" name="v"> No</label></fieldset>""")
    assert page.splitlines() == [
        "Do you need a visa?",
        '  [1] radio button "Yes"',
        '  [2] radio button "No"',
    ]


async def test_a_number_belongs_to_one_element_for_good() -> None:
    html = """
      <button onclick="this.remove(); document.body.append(
        Object.assign(document.createElement('button'), {textContent: 'New'}))">Old</button>
      <button>Stays</button>"""
    async with opened(html) as tools:
        change = await tools.click(1)
        assert change == (
            'Now on the page:\n[3] button "New"\nNo longer on the page:\n[1] button "Old"'
        )
        assert await tools.read_page() == '[2] button "Stays"\n[3] button "New"'
        with pytest.raises(ToolError, match="there is no element 1 on this page"):
            await tools.click(1)


async def test_a_change_is_told_under_the_question_it_belongs_to() -> None:
    html = """
      <fieldset><legend>Do you need a visa?</legend>
        <label><input type="radio" name="v"> Yes</label>
        <label><input type="radio" name="v"> No</label></fieldset>"""
    async with opened(html) as tools:
        assert await tools.click(2) == (
            'Now on the page:\nDo you need a visa?\n  [2] radio button "No" (chosen)'
        )


async def test_a_block_with_the_same_questions_as_one_before_is_told_in_full() -> None:
    html = """
      <fieldset><legend>Job 1</legend><p>Leave out short jobs.</p>
        <div role="group" aria-label="From (required)"><label>Year <input></label></div></fieldset>
      <button onclick="const next = document.querySelector('fieldset').cloneNode(true);
        next.querySelector('legend').textContent = 'Job 2'; this.before(next)">Add</button>"""
    async with opened(html) as tools:
        assert (await tools.click(2)).splitlines() == [
            "Now on the page:",
            "Job 2",
            "  Leave out short jobs.",
            "  From (required)",
            '    [3] text field "Year"',
        ]


async def test_what_the_page_did_on_its_own_is_told_with_the_next_step_that_fails() -> None:
    html = """<label>Name <input value="Ada"></label><label>Start <input type="date"></label>
      <label>Years <input type="number"></label>"""
    async with opened(html) as tools:
        await tools.page.evaluate("() => { document.querySelector('input').value = 'Grace'; }")
        with pytest.raises(ToolError) as failure:
            await tools.fill(3, "five")
        assert failure.value.reason.startswith("Locator.fill")
        assert '[1] text field "Name" = "Grace"' in str(failure.value)
        assert "Nothing changed" in await tools.fill(1, "Grace")


async def test_words_that_only_moved_are_no_change() -> None:
    html = """<p>First</p><p>Second</p>
      <button onclick="document.body.prepend(document.querySelectorAll('p')[1])">Swap</button>"""
    async with opened(html) as tools:
        assert await tools.click(1) == "Nothing changed on the page."


async def test_an_action_waits_for_what_the_page_does_late() -> None:
    html = """
      <button onclick="setTimeout(() => document.querySelector('p').textContent = 'Saved', 200)">
        Save</button><p>Not saved</p>"""
    async with opened(html) as tools:
        assert "Saved" in await tools.click(1)


async def test_a_list_takes_only_its_own_options_and_can_be_cleared() -> None:
    html = """<label>Notice <select><option value="">Choose</option><option>None</option>
      <option>1 month</option></select></label>"""
    async with opened(html) as tools:
        with pytest.raises(ToolError, match=r"'2 months' is not an option. Options: None \| 1"):
            await tools.choose(1, "2 months")
        assert '= "1 month"' in await tools.choose(1, "1 month")
        cleared = await tools.choose(1, "")
        assert cleared.endswith('[1] list "Notice" options: None | 1 month')


@pytest.mark.parametrize("wrong", ["tomorrow", "31.01.2027", "2027-02-30", "20270131"])
async def test_a_date_the_browser_would_drop_in_silence_is_refused(wrong: str) -> None:
    async with opened('<label>Start <input type="date"></label>') as tools:
        with pytest.raises(ToolError, match="Write it as YYYY-MM-DD"):
            await tools.fill(1, wrong)
        assert "= " not in await tools.read_page()


@pytest.mark.parametrize(
    ("written", "held"),
    [
        ("12 000,5", "12000.5"), ("19,000", "19000"), ("1,234,567.5", "1234567.5"),
        ("12\N{NO-BREAK SPACE}000", "12000"), ("0,125", "0.125"), ("7.25", "7.25"),
    ],
)  # fmt: skip
async def test_a_number_may_be_written_the_way_people_write_it(written: str, held: str) -> None:
    async with opened('<label>Salary <input type="number" step="any"></label>') as tools:
        assert f'= "{held}"' in await tools.fill(1, written)


async def test_a_value_that_is_no_text_never_becomes_one() -> None:
    async with opened("<label>Name <input></label>") as tools:
        no_texts: list[JsonValue] = [None, True, ["Ada"]]
        for wrong in no_texts:
            with pytest.raises(ToolError, match="text has to be a text, not"):
                await tools.call("fill", {"element": 1, "text": wrong})
        no_numbers: list[JsonValue] = [None, True, 1.5, "one"]
        for wrong in no_numbers:
            with pytest.raises(ToolError, match="element has to be a number, not"):
                await tools.call("fill", {"element": wrong, "text": "Ada"})
        for written in (1, "1", 1.0):
            assert "Nothing" not in await tools.call("fill", {"element": written, "text": 7})
            await tools.fill(1, "")


async def test_an_element_that_is_covered_is_reported_and_the_run_goes_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("applybench.agents.tools.ACTION_TIMEOUT", 300)
    html = """<button>Apply</button>
      <div style="position: fixed; inset: 0; background: white"></div>"""
    async with opened(html) as tools:
        with pytest.raises(ToolError, match="Timeout 300ms exceeded"):
            await tools.click(1)
        assert '[1] button "Apply"' in await tools.read_page()


async def test_the_resume_goes_into_a_file_field_only(tmp_path: Path) -> None:
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.7")
    html = '<label>CV <input type="file"></label><button>Send</button>'
    async with opened(html, resume) as tools:
        await tools.upload_resume(1)
        name = await tools.page.locator("input").evaluate("input => input.files[0].name")
        assert name == "resume.pdf"
        with pytest.raises(ToolError, match="is a button and takes no file"):
            await tools.upload_resume(2)


def test_every_tool_is_described_the_way_it_can_be_called() -> None:
    for tool in TOOLS:
        assert callable(getattr(BrowserTools, tool.name))
        schema = tool.schema()
        assert schema["required"] == list(tool.parameters)
        assert schema["additionalProperties"] is False
