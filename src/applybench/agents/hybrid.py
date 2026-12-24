"""The reference agent with rules in front of its model.

Every application asks for a name, an email address and a phone number in words that rules know.
The model gets the questions that need reading.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import ClassVar

from applybench.agents.chat import Chat
from applybench.agents.reference import ReferenceAgent
from applybench.agents.reference.brain import Brain
from applybench.agents.reference.facts import Fact
from applybench.agents.reference.questions import Question, Shape
from applybench.agents.rules import CONTACT_DETAILS

_FACTS = {
    "given_name": "given name",
    "family_name": "family name",
    "email": "email",
    "phone": "phone",
    "city": "address: city",
    "profile": "links: profile",
    "website": "links: website",
}
_COUNTRY = re.compile(r"^(country|kraj)\b", re.I)
_TYPED = (Shape.TEXT, Shape.PHONE, Shape.SEARCH)
# A longer label may ask for the email address of somebody else.
MOST_WORDS = 6


def contact_detail(question: Question) -> str:
    """The name of the fact that a label plainly asks for, or nothing."""
    label = question.label
    if len(label.split()) > MOST_WORDS or question.controls[0].kind == "long text field":
        return ""
    if question.shape in (*_TYPED, Shape.LIST) and _COUNTRY.search(label):
        return "address: country"
    if question.shape not in _TYPED:
        return ""
    found = {_FACTS[key] for pattern, key in CONTACT_DETAILS if pattern.search(label)}
    # "Email or phone" and "Imię i nazwisko" ask for two of them.
    return found.pop() if len(found) == 1 else ""


class RulesFirst(Brain):
    async def match(
        self, questions: Sequence[Question], facts: Sequence[Fact]
    ) -> list[Fact | None]:
        if any(fact.source != "profile" for fact in facts):
            return await super().match(questions, facts)
        by_name = {fact.name: fact for fact in facts}
        asked = [contact_detail(question) for question in questions]
        rest = [question for question, name in zip(questions, asked, strict=True) if not name]
        said = iter(await super().match(rest, facts) if rest else [])
        # A contact detail that the profile does not have is left to the candidate.
        return [by_name.get(name) if name else next(said) for name in asked]


class HybridAgent(ReferenceAgent):
    name: ClassVar[str] = "hybrid"

    def __init__(self, brain: Callable[[Chat], Brain] = RulesFirst) -> None:
        super().__init__(brain)
