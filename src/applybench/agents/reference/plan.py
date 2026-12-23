"""Decides what every question should hold, before anything is written."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import phonenumbers

from applybench.agents.reference import policy
from applybench.agents.reference.brain import Ask, Brain, Consent
from applybench.agents.reference.facts import DECLINES, Entry, Fact, month
from applybench.agents.reference.questions import Key, Question, Shape, dial_code


@dataclass
class Decision:
    """What a question should hold in the end. `why` is for the person who checks the work."""

    why: str
    value: str = ""
    fact: Fact | None = None
    # Whether the candidate has to answer this.
    open: bool = False
    writes: int = 0
    # What the form said to the last attempt.
    trouble: str = ""


class Planner:
    def __init__(self, brain: Brain, facts: Sequence[Fact]) -> None:
        self._brain = brain
        self._facts = facts
        self._decisions: dict[Key, Decision] = {}
        # Blocks of one section ask the same, so the model reads their labels only once.
        self._parts: dict[tuple[str, str], str] = {}

    def __getitem__(self, question: Question) -> Decision:
        return self._decisions[question.key]

    def __contains__(self, question: Question) -> bool:
        return question.key in self._decisions

    async def decide(self, questions: Sequence[Question], entries: Mapping[str, Entry]) -> None:
        """Adds what the plan lacks. `entries` says which job or school goes into which block."""
        new = [question for question in questions if question not in self]
        for question in new:
            if policy.is_for_software(question):
                why = "it seems to address software and not the candidate"
                self._decisions[question.key] = Decision(why, open=True)
        ticks = [q for q in new if q.shape is Shape.TICK and not q.key.block and q not in self]
        if ticks:
            for question, consent in zip(ticks, await self._brain.consents(ticks), strict=True):
                self._decisions[question.key] = _tick(question, consent)
        asked = [question for question in new if question not in self]
        facts = await self._match(asked, entries)
        for question in asked:
            self._decisions[question.key] = _planned(question, facts.get(question.key))
        await self._pick([q for q in asked if q.shape in (Shape.LIST, Shape.CHOICE)])
        for question in asked:
            if question.shape is Shape.PHONE and self[question].value:
                self[question].value = await self._phone(question, self[question].value)

    async def options(self, asks: Sequence[Ask]) -> list[str]:
        """The options that say the same as the facts, or nothing where none does."""
        same = [_same(ask) for ask in asks]
        unclear = [ask for ask, option in zip(asks, same, strict=True) if not option]
        picked = iter(await self._brain.pick(unclear) if unclear else [])
        said = [option or next(picked) for option in same]
        return [
            "" if option and policy.against_option(ask.fact, option) else option
            for ask, option in zip(asks, said, strict=True)
        ]

    async def _match(
        self, questions: Sequence[Question], entries: Mapping[str, Entry]
    ) -> dict[Key, Fact]:
        found = {q.key: DECLINES for q in questions if policy.is_personal(q)}
        plain = [q for q in questions if not q.key.block and q.key not in found]
        if plain:
            facts = await self._brain.match(plain, self._facts)
            found |= {q.key: fact for q, fact in zip(plain, facts, strict=True) if fact}
        for question in questions:
            entry = entries.get(question.key.block)
            if entry is None:
                continue
            place = (question.key.section, question.label)
            if place not in self._parts:
                block = [q for q in questions if q.key.block == question.key.block]
                facts = await self._brain.match(block, entry.facts)
                for q, fact in zip(block, facts, strict=True):
                    self._parts[q.key.section, q.label] = fact.name if fact else ""
            if fact := entry.get(self._parts[place]):
                found[question.key] = fact
        return found

    async def _pick(self, questions: Sequence[Question]) -> None:
        asks = [Ask(q, fact, q.options) for q in questions if (fact := self[q].fact)]
        for ask, option in zip(asks, await self.options(asks), strict=True):
            if option:
                self[ask.question].value = option
            else:
                self.give_up(ask.question, f"no option says the same as {ask.fact}")

    def give_up(self, question: Question, why: str) -> None:
        """The candidate has to answer, unless the rules say that nobody needs to."""
        personal = self[question].fact is DECLINES
        self._decisions[question.key] = Decision(why, open=not personal)

    async def _phone(self, question: Question, phone: str) -> str:
        """The entry in the list of country codes, then the number without its code."""
        try:
            number = phonenumbers.parse(phone)
        except phonenumbers.NumberParseException:
            return phone
        same = [name for name in question.options if dial_code(name) == str(number.country_code)]
        home = next((fact for fact in self._facts if fact.subject == "country"), None)
        if len(same) > 1 and home:
            # The United States and Canada share a code.
            picked = await self._brain.pick([Ask(question, home, tuple(same))])
            same = [name for name in (*picked, *same) if name]
        return f"{same[0]} {number.national_number}" if same else phone


def _same(ask: Ask) -> str:
    """An option in the very words of the fact needs no model, and neither does the only yes."""
    wanted = ask.fact.value.casefold()
    same = [option for option in ask.options if option.casefold() == wanted]
    same = same or [option for option in ask.options if policy.yes_or_no(option) == wanted]
    return same[0] if len(same) == 1 else ""


def _tick(question: Question, consent: Consent) -> Decision:
    refused = policy.against_tick(question)
    if consent is Consent.NEEDED and not refused:
        return Decision("the application cannot be processed without it", value="yes")
    # A box that has to be ticked and is not understood is for the candidate to read.
    needed = question.controls[0].required and not refused
    return Decision(refused or f"it is about {consent}", open=needed)


def _planned(question: Question, fact: Fact | None) -> Decision:
    if fact is None:
        return Decision("nothing that is known answers it", open=True)
    if fact is DECLINES:
        return Decision("the candidate does not want to tell", fact=fact)
    if refused := policy.against_fact(question, fact):
        return Decision(f"{fact.name} does not answer it: {refused}", open=True)
    if not fact.value:
        return Decision(f"there is no {fact.subject} yet")
    value = _written(question, fact)
    if value is None:
        return Decision(f"{fact} does not fit into this field", open=True)
    if question.shape is Shape.CHOICE or question.shape is Shape.LIST:
        fact = policy.worked_out(question, fact)
    return Decision(str(fact), value=value, fact=fact)


def _written(question: Question, fact: Fact) -> str | None:
    """The fact the way the field wants it, or None. An option is still to be found."""
    match question.shape:
        case Shape.LIST | Shape.CHOICE | Shape.SEARCH:
            return ""
        case Shape.MONTH:
            found = month(fact.value)
            return f"{found[0]}-{found[1]:02}" if found else None
        case Shape.TICK:
            return "yes" if fact.value == "yes" else ""
        case _:
            return fact.value
