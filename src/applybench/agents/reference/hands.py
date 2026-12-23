"""Brings a question into the state the plan wants. Knows how forms work and not what they ask."""

from __future__ import annotations

from applybench.agents.reference.questions import Question, Shape
from applybench.agents.tools import BrowserTools
from applybench.agents.view import Control


class Hands:
    """Every step of the agent in the browser goes through here, each with its reason."""

    def __init__(self, tools: BrowserTools) -> None:
        self._tools = tools
        self.steps = 0

    async def _do(self, tool: str, control: Control, why: str, **more: str) -> None:
        self.steps += 1
        await self._tools.call(tool, {"element": control.number, **more}, why)

    async def press(self, control: Control, why: str) -> None:
        await self._do("click", control, why)

    async def upload(self, control: Control, why: str) -> None:
        await self._do("upload_resume", control, why)

    async def type(self, control: Control, text: str, why: str) -> None:
        await self._do("fill", control, why, text=text)

    async def select(self, control: Control, option: str, why: str) -> None:
        await self._do("choose", control, why, option=option)

    async def write(self, question: Question, value: str, why: str) -> None:
        """An empty value takes back what the form holds."""
        first, *more = question.controls
        match question.shape:
            case Shape.LIST:
                await self.select(first, value, why)
            case Shape.CHOICE:
                # Pressing a chosen button again takes the choice back.
                await self.press(question.control(value or question.answer()), why)
            case Shape.TICK:
                await self.press(first, why)
            case Shape.MONTH:
                year, _, month = value.partition("-")
                await self.select(first, first.options[int(month) - 1] if month else "", why)
                await self.type(more[0], year, why)
            case Shape.PHONE:
                country = next((name for name in question.options if value.startswith(name)), "")
                if country:
                    await self.select(first, country, why)
                await self.type(more[0], value.removeprefix(country).strip(), why)
            case _:
                await self.type(first, value, why)
