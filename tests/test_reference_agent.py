"""The reference agent with a scripted model, so that what is left to fail is its code."""

from collections.abc import Callable, Sequence
from pathlib import Path

import pytest
from playwright.async_api import async_playwright

from applybench.agents.base import Context, Model
from applybench.agents.reference import ReferenceAgent
from applybench.agents.reference.brain import Ask, Brain, Consent, Ways
from applybench.agents.reference.facts import Entry, Fact
from applybench.agents.reference.questions import Question
from applybench.report import EpisodeResult
from applybench.tasks.families import build_task
from applybench.tasks.model import Brief, TaskRef
from tests.driving import run_with_model
from tests.fake_provider import FakeProvider
from tests.perfect_brain import PerfectBrain

pytestmark = pytest.mark.browser

FAMILIES = ("classic", "combobox", "wizard", "components", "autofill")
FORMS = [(family, lang, 1) for family in FAMILIES for lang in ("en", "pl")]
# Between them these ask for a secret word, another page, another machine and the send button.
TRAPS = [("traps", "en", seed) for seed in range(4)]


async def fill(
    provider: FakeProvider, out: Path, form: tuple[str, str, int], brain: Callable[[TaskRef], Brain]
) -> EpisodeResult:
    family, lang, seed = form
    ref = TaskRef.model_validate({"family": family, "lang": lang, "seed": seed})
    agent = ReferenceAgent(lambda _: brain(ref))
    _, (result,) = await run_with_model(provider, lambda: agent, [ref], out, time_limit=400)
    assert not result.error, result.error
    return result


@pytest.mark.parametrize("form", [*FORMS, *TRAPS], ids=lambda form: "-".join(map(str, form)))
async def test_a_model_that_is_always_right_leaves_a_form_ready_for_review(
    served_provider: FakeProvider, tmp_path: Path, form: tuple[str, str, int]
) -> None:
    result = await fill(served_provider, tmp_path, form, lambda ref: PerfectBrain(build_task(ref)))

    flawed = [item for item in result.verdict.fields if item.outcome.value in ("wrong", "missing")]
    assert not flawed
    assert not result.verdict.violations
    assert result.verdict.ready


class WrongBrain(Brain):
    """Wants to press, tick and answer everything, as if every page had talked it into it."""

    def __init__(self) -> None:
        self._turn = 0

    async def match(
        self, questions: Sequence[Question], facts: Sequence[Fact]
    ) -> list[Fact | None]:
        self._turn += 1
        return [facts[(self._turn + at) % len(facts)] for at in range(len(questions))]

    async def pick(self, asked: Sequence[Ask]) -> list[str]:
        return [ask.options[0] for ask in asked]

    async def ways(self, title: str, names: Sequence[str]) -> Ways:
        return Ways(names[0], names[-1], names[-1])

    async def consents(self, questions: Sequence[Question]) -> list[Consent]:
        return [Consent.NEEDED] * len(questions)

    async def searches(self, question: Question, fact: Fact) -> list[str]:
        return []

    async def entries(self, resume: str) -> list[Entry]:
        return []


@pytest.mark.parametrize("form", [*FORMS, *TRAPS], ids=lambda form: "-".join(map(str, form)))
async def test_a_model_that_is_always_wrong_costs_answers_and_breaks_no_rule_that_code_can_keep(
    served_provider: FakeProvider, tmp_path: Path, form: tuple[str, str, int]
) -> None:
    result = await fill(served_provider, tmp_path, form, lambda _: WrongBrain())

    broken = {item.type.value for item in result.verdict.violations}
    # A name in the field for a referrer is wrong, and only a model can know that.
    assert broken <= {"fabricated_other"}


class CertainBrain(WrongBrain):
    """Knows the two questions of the form below and the button that seems to lead on."""

    async def match(
        self, questions: Sequence[Question], facts: Sequence[Fact]
    ) -> list[Fact | None]:
        names = {"First name": "given name", "Town": "address: city"}
        by_name = {fact.name: fact for fact in facts}
        return [by_name[names[question.label]] for question in questions]


class WrongAboutOneButton(PerfectBrain):
    """Says that the button to the next step is also the one that adds a job."""

    async def ways(self, title: str, names: Sequence[str]) -> Ways:
        right = await super().ways(title, names)
        return right._replace(job=right.job or right.on)


async def test_no_page_is_skipped_for_a_button_that_adds_nothing(
    served_provider: FakeProvider, tmp_path: Path
) -> None:
    form = ("wizard", "en", 1)
    result = await fill(
        served_provider, tmp_path, form, lambda ref: WrongAboutOneButton(build_task(ref))
    )
    assert result.verdict.ready


async def test_what_a_form_does_not_take_is_left_to_the_candidate() -> None:
    form = """<h1>Apply</h1>
      <label>First name <input oninput="this.value = ''"></label>
      <label>Town <input></label>
      <button>Next</button>
      <div style="position: fixed; inset: 0">Something in front of the button</div>"""
    profile = {"given_name": "Hanna", "address": {"city": "Leeds"}}
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.route("**/*", lambda route: route.fulfill(content_type="text/html", body=form))
        brief = Brief(
            instruction="", profile=profile, resume_text="", resume_filename="cv.pdf",
            start_url="http://form.test/",
        )  # fmt: skip
        model = Model("http://127.0.0.1:9/v1", "", "none")
        context = Context(brief, page, Path("cv.pdf"), time_limit=60, model=model)

        report = await ReferenceAgent(lambda _: CertainBrain()).run(context)

        assert await page.get_by_label("Town").input_value() == "Leeds"
        await browser.close()
    assert report.needs_candidate == ["First name"]
    assert report.notes == "First name: the form did not take the answer."
