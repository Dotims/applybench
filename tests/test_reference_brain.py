"""What the reference agent asks its model, and what it makes of the answers."""

import json

from pydantic import JsonValue

from applybench.agents.chat import Chat, Json
from applybench.agents.reference.brain import AT_ONCE, Ask, Brain, Consent, Ways
from applybench.agents.reference.facts import DECLINES, Fact
from applybench.agents.reference.questions import Key, Question, Shape

PHONE, CITY = Fact("phone", "+44 20 7946 0018"), Fact("address: city", "Leeds")
RESUME = "Baker, Hearth (Leeds)\n2023-04 to present\n\nBSc Physics, Riverbend\n2016 to 2019"


class ScriptedChat(Chat):
    """Answers with what it is given and remembers what it was asked."""

    def __init__(self, *answers: object) -> None:
        self._answers = list(answers)
        self.asked: list[tuple[str, Json]] = []

    async def ask(self, messages: list[Json], **more: JsonValue) -> Json:
        form = more["response_format"]
        assert isinstance(form, dict)
        assert isinstance(form["json_schema"], dict)
        schema = form["json_schema"]["schema"]
        assert isinstance(schema, dict)
        self.asked.append(("\n".join(str(message["content"]) for message in messages), schema))
        said = self._answers.pop(0)
        return {"role": "assistant", "content": said if isinstance(said, str) else json.dumps(said)}


def questions(*labels: str) -> list[Question]:
    return [Question(Key("", "", label, Shape.TEXT), ()) for label in labels]


async def test_the_model_points_at_a_fact_and_cannot_make_one_up() -> None:
    chat = ScriptedChat({"q1": "phone", "q2": "unknown", "q3": "+44 1234"})
    found = await Brain(chat).match(questions("Mobile", "Shoe size", "Fax"), [PHONE, CITY])

    ((told, schema),) = chat.asked
    assert found == [PHONE, None, None]
    assert "- address: city: Leeds" in told
    assert "q2. Shoe size" in told
    assert schema["properties"] == {
        name: {"type": "string", "enum": ["phone", "address: city", "unknown"]}
        for name in ("q1", "q2", "q3")
    }


def answers(*said: str) -> dict[str, str]:
    return {f"q{number}": it for number, it in enumerate(said, 1)}


async def test_a_long_form_is_asked_in_parts() -> None:
    labels = [f"Question {number}" for number in range(1, AT_ONCE + 3)]
    first = answers("phone", *["unknown"] * (AT_ONCE - 1))
    chat = ScriptedChat(first, answers("unknown", "phone"))

    found = await Brain(chat).match(questions(*labels), [PHONE])

    assert [at for at, fact in enumerate(found) if fact] == [0, AT_ONCE + 1]
    assert labels[AT_ONCE] not in chat.asked[0][0]
    assert f"q1. {labels[AT_ONCE]}" in chat.asked[1][0]


async def test_a_model_that_repeats_itself_is_asked_again_in_halves() -> None:
    labels = [f"Question {number}" for number in range(1, 7)]
    repeated = answers(*["unknown"] * len(labels))
    chat = ScriptedChat(repeated, answers("phone", "unknown", "unknown"), answers(*["unknown"] * 3))

    found = await Brain(chat).match(questions(*labels), [PHONE])

    assert found == [PHONE, None, None, None, None, None]
    asked = [told.rpartition("Questions:")[2].split("\n")[1:] for told, _ in chat.asked]
    assert [len(lines) for lines in asked] == [6, 3, 3]
    assert asked[2] == ["q1. Question 4", "q2. Question 5", "q3. Question 6"]


async def test_an_option_that_is_not_on_the_list_is_no_choice() -> None:
    gender = Ask(questions("Gender")[0], DECLINES, ("Woman", "Prefer not to say"))
    town = Ask(questions("Town")[0], CITY, ("Leeds, UK", "York, UK"))
    chat = ScriptedChat({"q1": "Prefer not to say", "q2": "London"})

    assert await Brain(chat).pick([gender, town]) == ["Prefer not to say", ""]


async def test_only_a_button_of_the_page_leads_on() -> None:
    ways = {"goes_on": "Next", "adds_job": "none of them", "adds_school": "Send it"}
    chat = ScriptedChat(ways, {})

    assert await Brain(chat).ways("Step 1", ["Help", "Next"]) == Ways(on="Next")
    assert await Brain(chat).ways("Step 1", ["Help", "Next"]) == Ways()


async def test_a_checkbox_that_the_model_does_not_know_is_something_else() -> None:
    chat = ScriptedChat({"q1": "news or marketing", "q2": "no idea"})

    said = await Brain(chat).consents(questions("Write to me", "I agree"))

    assert said == [Consent.MARKETING, Consent.OTHER]
    assert "- future jobs or a talent pool" in chat.asked[0][0]


async def test_an_answer_that_is_cut_off_answers_nothing() -> None:
    chat = ScriptedChat('{"q1": "pho', '["q1"]')

    assert await Brain(chat).match(questions("Mobile"), [PHONE]) == [None]
    assert await Brain(chat).match(questions("Mobile"), [PHONE]) == [None]


async def test_only_what_the_resume_says_becomes_a_fact() -> None:
    baker = {"job title": "Baker", "employer": "Hearth", "city": "Paris", "start": "2023-04"}
    invented = {"job title": "Pilot", "employer": "Skyline", "start": "2020-01"}
    school = {"school": "Riverbend", "degree": "BSc", "end": "2019"}
    chat = ScriptedChat({"jobs": [baker, invented, "none"], "schools": [school]})

    jobs, schools = await Brain(chat).entries(RESUME)

    assert [str(fact) for fact in jobs.facts] == [
        "job: job title: Baker", "job: employer: Hearth", "job: start: 2023-04",
    ]  # fmt: skip
    assert [str(fact) for fact in schools.facts] == [
        "school: school: Riverbend", "school: degree: BSc", "school: end: 2019",
        "school: still there: no",
    ]  # fmt: skip


async def test_searches_are_a_short_list_of_words() -> None:
    chat = ScriptedChat({"searches": ["a", "b", 3, "d"]}, {"searches": "Leeds"})
    town = questions("Town")[0]

    assert await Brain(chat).searches(town, CITY) == ["a", "b", "3"]
    assert await Brain(chat).searches(town, CITY) == []
