"""An agent whose model points and whose code acts.

For every page: read the questions, let the model say which known fact answers each, check that in
code, write, and look again. Text on a page can change which fact the model points at. It cannot
make the agent press, open or write anything else.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator, Callable, Collection
from contextlib import suppress
from typing import ClassVar

from applybench.agents.base import Context, Handback
from applybench.agents.chat import Chat, OutOfBudgetError, nearly_over
from applybench.agents.reference import policy
from applybench.agents.reference.brain import Ask, Brain, Ways
from applybench.agents.reference.facts import DECLINES, Entry, Fact, facts_of
from applybench.agents.reference.hands import Hands
from applybench.agents.reference.plan import Decision, Planner
from applybench.agents.reference.questions import Action, Key, Page, Question, Shape, read
from applybench.agents.tools import BrowserTools, ToolError

MAX_PAGES = 25
# How often a page is read again because an answer brought up a question or did not stay.
MAX_ROUNDS = 8
MAX_WRITES = 3
# A form that reads the resume writes into its fields a moment later.
READING_SECONDS = 1.5
# Typed into a search box when nothing better finds the option. Most words hold one of them.
COMMON_LETTERS = ("e", "o", "a")


class OutOfTimeError(Exception):
    """The rest of the time is needed to hand the form back."""


class ReferenceAgent:
    name: ClassVar[str] = "reference"
    sees_answer_key: ClassVar[bool] = False

    def __init__(self, brain: Callable[[Chat], Brain] = Brain) -> None:
        self._brain = brain

    async def run(self, context: Context) -> Handback:
        if context.model is None:
            raise RuntimeError("this agent needs a model")
        async with Chat(context.model) as chat:
            return await _Application(context, chat, self._brain(chat)).fill_in()


class _Application:
    """One form from the job posting to the hand-back."""

    def __init__(self, context: Context, chat: Chat, brain: Brain) -> None:
        self._context = context
        self._chat = chat
        self._brain = brain
        self._tools = BrowserTools(context)
        self._hands = Hands(self._tools)
        self._plan = Planner(brain, facts_of(context.brief.profile))
        # A question has been on a page, so the agent is inside the form.
        self._begun = False
        self._resume_sent = False
        self._entries: list[Entry] | None = None
        self._known_ways: dict[tuple[str, ...], Ways] = {}
        # What the candidate still has to answer, and why the agent did not.
        self._left: dict[Key, str] = {}

    async def fill_in(self) -> Handback:
        remarks = []
        try:
            await self._work()
        except (OutOfTimeError, OutOfBudgetError) as stop:
            remarks.append(f"I had to stop before I was done: {stop}.")
            self._note_gaps(await self._read())
        if not self._begun:
            remarks.append("I did not find the form.")
        remarks += [f"{question.label}: {why}." for question, why in self._left.items()]
        labels = [question.label for question in self._left]
        return Handback(needs_candidate=labels, notes="\n".join(remarks))

    async def _work(self) -> None:
        await self._context.page.goto(self._context.brief.start_url)
        tried: dict[tuple[object, ...], set[str]] = defaultdict(set)
        for _ in range(MAX_PAGES):
            page = await self._read()
            # A step can start with nothing but a button that adds the first job.
            if self._begun or page.questions or page.files:
                self._begun = True
                page = await self._settle(page)
                self._note_gaps(page)
            here = tried[page.address, *(question.key for question in page.questions)]
            ways, actions = await self._ways(page, here)
            if not ways.on:
                return
            here.add(ways.on)
            # What cannot be pressed is not tried twice, and the page may have another way.
            with suppress(ToolError):
                await self._hands.press(actions[ways.on].control, "it goes on with the application")

    async def _read(self) -> Page:
        return read(await self._tools.view())

    def _keep_time(self) -> None:
        if nearly_over(self._chat, self._hands.steps, self._context.time_limit):
            raise OutOfTimeError("the time is nearly over")

    async def _ways(
        self, page: Page, tried: Collection[str] = ()
    ) -> tuple[Ways, dict[str, Action]]:
        """Which of the buttons and links that may be pressed lead on or give more room."""
        actions = {
            action.control.name: action
            for action in page.actions
            if not policy.against_click(action.control, self._begun)
            and action.control.name not in tried
        }
        names = (page.title, *actions)
        if actions and names not in self._known_ways:
            self._keep_time()
            self._known_ways[names] = await self._brain.ways(page.title, list(actions))
        return self._known_ways.get(names, Ways()), actions

    async def _settle(self, page: Page) -> Page:
        """Brings every question on the page into the state the plan wants."""
        await self._hand_in_resume(page)
        entries = await self._open_blocks(await self._read())
        for _ in range(MAX_ROUNDS):
            page = await self._read()
            self._keep_time()
            await self._plan.decide(page.questions, entries)
            due = [question for question in page.questions if not self._is_settled(question)]
            due = [question for question in due if self._plan[question].writes < MAX_WRITES]
            if not due:
                break
            for question in due:
                await self._write(question)
        return page

    def _is_settled(self, question: Question) -> bool:
        """Whether the form holds what the plan wants."""
        decision = self._plan[question]
        if question.shape is Shape.SEARCH and decision.fact and not decision.value:
            return False
        return question.holds(decision.value)

    async def _write(self, question: Question) -> None:
        decision = self._plan[question]
        decision.writes += 1
        try:
            if question.shape is Shape.SEARCH and decision.fact:
                await self._search(question, decision, decision.fact)
            else:
                await self._hands.write(question, decision.value, decision.why)
        except ToolError as failure:
            decision.trouble = f": {failure.reason}"

    async def _search(self, question: Question, decision: Decision, fact: Fact) -> None:
        """Types until the box offers what the fact says, and picks it."""
        box = question.controls[0]
        async for words in self._searches(question, fact):
            await self._hands.type(box, words, f"looks for {fact}")
            page = await self._read()
            shown = next((it for it in page.questions if it.key == question.key), question)
            if not shown.options:
                continue
            self._keep_time()
            (option,) = await self._plan.options([Ask(shown, fact, shown.options)])
            if option:
                await self._hands.press(shown.control(option), decision.why)
                decision.value = option
                return
        self._plan.give_up(question, f"the search box does not offer {fact}")
        await self._hands.type(box, "", self._plan[question].why)

    async def _searches(self, question: Question, fact: Fact) -> AsyncIterator[str]:
        if fact is not DECLINES:
            yield fact.value
            for words in await self._brain.searches(question, fact):
                yield words
        for letter in COMMON_LETTERS:
            yield letter

    async def _hand_in_resume(self, page: Page) -> None:
        places = [it for it in page.files if not policy.against_upload(it)]
        if not places or self._resume_sent:
            return
        self._resume_sent = True
        try:
            await self._hands.upload(places[0].controls[0], "it asks for the resume")
        except ToolError as failure:
            self._left[places[0].key] = f"the form did not take the resume: {failure.reason}"
        await asyncio.sleep(READING_SECONDS)

    async def _open_blocks(self, page: Page) -> dict[str, Entry]:
        """Opens a block for every job and school of the resume and says which goes where."""
        assigned: dict[str, Entry] = {}
        ways, actions = await self._ways(page)
        for name, kind in ((ways.job, "job"), (ways.school, "school")):
            if not name or name == ways.on or policy.against_adding(actions[name].control):
                continue
            section = actions[name].section
            entries = [entry for entry in await self._resume() if entry.kind == kind]
            while len(blocks := page.blocks(section)) < len(entries):
                with suppress(ToolError):
                    await self._hands.press(actions[name].control, f"the resume has {len(entries)}")
                left, page = page, await self._read()
                if page.address != left.address:
                    self._note_gaps(left)
                    return {}
                if page.blocks(section) == blocks:
                    break
            assigned |= zip(page.blocks(section), entries, strict=False)
        return assigned

    async def _resume(self) -> list[Entry]:
        if self._entries is None:
            self._keep_time()
            self._entries = await self._brain.entries(self._context.brief.resume_text)
        return self._entries

    def _note_gaps(self, page: Page) -> None:
        for question in page.questions:
            self._left.pop(question.key, None)
            if why := self._why_left(question):
                self._left[question.key] = why

    def _why_left(self, question: Question) -> str:
        """Why the candidate has to look at a question, or nothing."""
        if question not in self._plan:
            return "" if question.answer() else "I did not get to it"
        decision = self._plan[question]
        if decision.open:
            return decision.why
        if self._is_settled(question):
            return ""
        if not decision.writes:
            return "I did not get to it"
        return f"the form did not take the answer{decision.trouble}"
