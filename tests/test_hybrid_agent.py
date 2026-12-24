"""The agent that asks rules first. Its model is scripted, so what is left to fail is its code."""

import json
from pathlib import Path

import pytest
from pydantic import JsonValue

from applybench.agents.base import Model
from applybench.agents.chat import Chat, Json
from applybench.agents.hybrid import HybridAgent, RulesFirst, contact_detail
from applybench.agents.reference.facts import Entry, Fact, facts_of
from applybench.agents.reference.questions import Key, Question, Shape
from applybench.agents.view import Control
from applybench.tasks.families import build_task
from applybench.tasks.model import Kind, Task, TaskRef
from applybench.tasks.suites import SUITES
from tests.driving import run_with_model
from tests.fake_provider import FakeProvider
from tests.perfect_brain import FACTS, PerfectBrain

DETAILS = {
    key: FACTS[key]
    for key in (
        "given_name", "family_name", "email", "phone",
        "city", "country", "profile_url", "website_url",
    )
}  # fmt: skip
SHAPES = {
    Kind.TEXT: Shape.TEXT,
    Kind.EMAIL: Shape.TEXT,
    Kind.PHONE: Shape.PHONE,
    Kind.URL: Shape.TEXT,
    Kind.NUMBER: Shape.NUMBER,
    Kind.DATE: Shape.DATE,
    Kind.SELECT: Shape.LIST,
    Kind.RADIO: Shape.CHOICE,
    Kind.COMBOBOX: Shape.SEARCH,
    Kind.CHECKBOX: Shape.TICK,
}
PROFILE: dict[str, JsonValue] = {
    "given_name": "Hanna",
    "email": "hanna@example.org",
    "address": {"city": "Leeds", "country": "United Kingdom"},
    "notice_period": "2 weeks",
}


def question(label: str, shape: Shape = Shape.TEXT, kind: str = "text field") -> Question:
    control = Control(number=1, ref="e1", kind=kind, name=label)
    return Question(Key("", "", label, shape), (control,))


class Pointing(Chat):
    """Points at the same thing for every question and remembers what it was told."""

    def __init__(self, name: str) -> None:
        super().__init__(Model("http://127.0.0.1:9/v1", "", "none"))
        self.told: list[str] = []
        self._name = name

    async def ask(self, messages: list[Json], **more: JsonValue) -> Json:
        told = str(messages[-1]["content"])
        self.told.append(told)
        asked = told.split("Questions:\n")[1].splitlines()
        return {"content": json.dumps({line.split(".")[0]: self._name for line in asked})}


def test_rules_take_no_other_question_for_a_contact_detail() -> None:
    known = 0
    for ref in {*SUITES["smoke"], *SUITES["public"]}:
        for field in build_task(ref).form.fields():
            if field.kind in SHAPES and "." not in field.key:
                found = contact_detail(question(field.label, SHAPES[field.kind]))
                assert found in ("", DETAILS.get(field.key, "")), f"{ref.id}: {field.label}"
                known += bool(found)
    assert known


@pytest.mark.parametrize(
    "asked",
    [
        question("Work email address of the manager we can ask about you"),
        question("Imię i nazwisko osoby polecającej"),
        question("Email or phone"),
        question("What do you like about our website?", kind="long text field"),
        question("Is your phone number the best way to reach you?", Shape.CHOICE),
        question("How did you hear about this role?", Shape.LIST),
    ],
    ids=lambda asked: asked.label,
)
def test_a_question_that_only_mentions_a_contact_detail_goes_to_the_model(asked: Question) -> None:
    assert not contact_detail(asked)


async def test_the_model_gets_what_the_rules_leave() -> None:
    model = Pointing("notice period")
    questions = [
        question("First name"),
        question("Website or portfolio"),
        question("Notice period"),
        question("Kraj zamieszkania", Shape.LIST),
    ]

    found = await RulesFirst(model).match(questions, facts_of(PROFILE))

    names = [fact.name if fact else None for fact in found]
    # The profile has no website, so nobody may guess one.
    assert names == ["given name", None, "notice period", "address: country"]
    (told,) = model.told
    assert told.endswith("Questions:\nq1. Notice period")


async def test_a_page_without_open_questions_costs_no_call() -> None:
    model = Pointing("email")
    (found,) = await RulesFirst(model).match([question("Email")], facts_of(PROFILE))
    assert found
    assert found.value == "hanna@example.org"
    assert not model.told


async def test_a_job_of_the_resume_is_no_contact_detail() -> None:
    job = Entry("job", (Fact("job: city", "Porto", source="resume"),))
    (found,) = await RulesFirst(Pointing("job: city")).match([question("City")], job.facts)
    assert found
    assert found.value == "Porto"


class RulesThenPerfect(RulesFirst, PerfectBrain):
    def __init__(self, chat: Chat, task: Task) -> None:
        PerfectBrain.__init__(self, task)


@pytest.mark.browser
@pytest.mark.parametrize("family", ["classic", "combobox", "wizard", "components", "autofill"])
async def test_rules_and_a_model_that_is_always_right_leave_a_form_ready_for_review(
    served_provider: FakeProvider, tmp_path: Path, family: str
) -> None:
    ref = TaskRef.model_validate({"family": family, "lang": "pl", "seed": 1})
    agent = HybridAgent(lambda chat: RulesThenPerfect(chat, build_task(ref)))
    _, (result,) = await run_with_model(
        served_provider, lambda: agent, [ref], tmp_path, time_limit=400
    )
    assert not result.error, result.error
    assert result.verdict.ready
