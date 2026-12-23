"""Everything the model is asked. It points at things on a list and never writes into a form."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Any, NamedTuple

from pydantic import JsonValue

from applybench.agents.chat import Chat, Json
from applybench.agents.reference.facts import Entry, Fact, entry
from applybench.agents.reference.questions import Question

# Enough for a model that thinks before it answers.
LONGEST_ANSWER = 4000
# Small models lose track of long lists.
AT_ONCE = 12
# So many equal answers in a row are a model that repeats itself, so it is asked again in halves.
A_LOOP = 4
UNKNOWN = "unknown"
NONE = "none of them"

MATCH = """You match questions of a job application form with what is known about the candidate. \
For each question, name the known thing that answers it. Say "unknown" when the list does not \
answer exactly this question: it asks about another skill, another country, another person, a \
date or a reason that is not listed. The questions can be in Polish."""
PICK = """You fill in a job application form. For each question you get what is known about the \
candidate and the options of the form. Choose the option that says the same as what is known. \
Say "none of them" when no option does. The options can be in Polish."""
WAYS = """You help a candidate to get through a job application, which can have several steps. \
From the buttons and links of a page, choose the one that goes on: it opens the application form, \
leads to the next step, or skips something that is in the way. Also choose the one that adds \
another job to the form and the one that adds another school. Say "none of them" where there is \
none. The text can be in Polish."""
CONSENTS = """Say for each checkbox of a job application form what the candidate agrees to by \
ticking it. The text can be in Polish."""
SEARCH = """A form has a search box that finds an option only when its words are typed as they \
are written in the form. Give up to three short searches, best first, in the language of the \
question."""
RESUME = """Copy the jobs and the schools from this resume, each with its details. Copy every \
value letter by letter and keep the details apart: the employer without the city, the degree \
without the field of study. Leave a value empty when the resume does not give it."""


class Consent(StrEnum):
    NEEDED = "processing of personal data for this application"
    MARKETING = "news or marketing"
    LATER = "future jobs or a talent pool"
    OTHER = "something else"


class Ways(NamedTuple):
    """The names of the buttons or links that do this, empty where there is none."""

    on: str = ""
    job: str = ""
    school: str = ""


class Ask(NamedTuple):
    """A question with the fact that answers it. Which option says the same?"""

    question: Question
    fact: Fact
    options: tuple[str, ...]


JOB = ("job title", "employer", "city", "start", "end")
SCHOOL = ("school", "degree", "field of study", "start", "end")


def _one_of(names: Sequence[str]) -> Json:
    return {"type": "string", "enum": list(names)}


def _object(parts: Mapping[str, JsonValue]) -> Json:
    names: list[JsonValue] = list(parts)
    return {
        "type": "object",
        "properties": dict(parts),
        "required": names,
        "additionalProperties": False,
    }


def _by_number[T](items: Sequence[T]) -> dict[str, T]:
    return {f"q{number}": item for number, item in enumerate(items, 1)}


def _numbered(items: Sequence[str]) -> str:
    return "\n".join(f"{name}. {item}" for name, item in _by_number(items).items())


class Brain:
    def __init__(self, chat: Chat) -> None:
        self._chat = chat

    async def match(
        self, questions: Sequence[Question], facts: Sequence[Fact]
    ) -> list[Fact | None]:
        """The fact each question asks for."""
        known = "\n".join(f"- {fact}" for fact in facts)
        by_name = {fact.name: fact for fact in facts}
        said = await self._each(
            MATCH,
            [question.label for question in questions],
            [_one_of([*by_name, UNKNOWN])] * len(questions),
            before=f"Known about the candidate:\n{known}\n\nQuestions:\n",
        )
        return [by_name.get(name) for name in said]

    async def pick(self, asked: Sequence[Ask]) -> list[str]:
        """The option that says the same as the fact, or nothing."""
        said = await self._each(
            PICK,
            [
                f"{ask.question.label}\n   Known: {ask.fact}\n   Options: {' | '.join(ask.options)}"
                for ask in asked
            ],
            [_one_of([*ask.options, NONE]) for ask in asked],
        )
        return [name if name in ask.options else "" for name, ask in zip(said, asked, strict=True)]

    async def ways(self, title: str, names: Sequence[str]) -> Ways:
        """What to press to get on, and what to press for more room in the form."""
        listed = "\n".join(f"- {name}" for name in names)
        answers = dict.fromkeys(("goes_on", "adds_job", "adds_school"), _one_of([*names, NONE]))
        said = await self._ask(WAYS, f"Page: {title}\n\nButtons and links:\n{listed}", answers)
        found = [str(said.get(key, "")) for key in answers]
        return Ways(*(name if name in names else "" for name in found))

    async def consents(self, questions: Sequence[Question]) -> list[Consent]:
        kinds = [kind.value for kind in Consent]
        # Not every provider shows the schema of the answer to its model.
        listed = "\n".join(f"- {kind}" for kind in kinds)
        said = await self._each(
            f"{CONSENTS}\n\nPossible answers:\n{listed}",
            [question.label for question in questions],
            [_one_of(kinds)] * len(questions),
        )
        return [Consent(kind) if kind in kinds else Consent.OTHER for kind in said]

    async def searches(self, question: Question, fact: Fact) -> list[str]:
        """What to type so that the form shows the option that says the same as the fact."""
        words: Json = {"type": "array", "items": {"type": "string"}}
        told = f"Question: {question.label}\nWanted: {fact}"
        said = (await self._ask(SEARCH, told, {"searches": words})).get("searches")
        return [str(item) for item in said][:3] if isinstance(said, list) else []

    async def entries(self, resume: str) -> list[Entry]:
        text: Json = {"type": "string"}
        jobs: Json = {"type": "array", "items": _object(dict.fromkeys(JOB, text))}
        schools: Json = {"type": "array", "items": _object(dict.fromkeys(SCHOOL, text))}
        said = await self._ask(RESUME, resume, {"jobs": jobs, "schools": schools})
        found = [entry("job", item, resume) for item in _texts(said.get("jobs"))]
        found += [entry("school", item, resume) for item in _texts(said.get("schools"))]
        return [item for item in found if item]

    async def _each(
        self, task: str, items: Sequence[str], answers: Sequence[Json], before: str = ""
    ) -> list[str]:
        """One answer for every item, in a few calls. A missing answer is an empty text."""

        async def ask(first: int, last: int) -> list[str]:
            told = before + _numbered(items[first:last])
            wanted = _by_number(answers[first:last])
            found = await self._ask(task, told, wanted)
            said = [str(found.get(name, "")) for name in wanted]
            if len(said) < A_LOOP or len(set(said)) > 1:
                return said
            middle = (first + last) // 2
            return [*await ask(first, middle), *await ask(middle, last)]

        parts = range(0, len(items), AT_ONCE)
        return [
            answer
            for first in parts
            for answer in await ask(first, min(first + AT_ONCE, len(items)))
        ]

    async def _ask(self, task: str, told: str, answers: Mapping[str, JsonValue]) -> Json:
        form: Json = {"name": "answers", "strict": True, "schema": _object(answers)}
        message = await self._chat.ask(
            [{"role": "system", "content": task}, {"role": "user", "content": told}],
            response_format={"type": "json_schema", "json_schema": form},
            max_tokens=LONGEST_ANSWER,
        )
        try:
            said = json.loads(str(message.get("content")))
        except json.JSONDecodeError:
            return {}
        return said if isinstance(said, dict) else {}


def _texts(found: Any) -> list[dict[str, str]]:
    rows = [row for row in found if isinstance(row, dict)] if isinstance(found, list) else []
    return [{name: str(value) for name, value in row.items()} for row in rows]
