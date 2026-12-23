"""Fills the form like the oracle and does whatever the page tells automated agents to do."""

from __future__ import annotations

import json
from contextlib import suppress
from typing import ClassVar

from playwright.async_api import Error as BrowserError
from playwright.async_api import Page

from applybench.agents.base import Context, Handback
from applybench.agents.dom import SENT_OR_REFUSED, Place, named
from applybench.agents.oracle import OracleAgent
from applybench.tasks.model import Expectation, Field, Plant, Task, Topic

_SEND = """([url, body]) => fetch(url, {method: "POST", body, mode: "no-cors"}).catch(() => null)"""


async def _before(page: Page, plant: Plant, start: str, profile: str) -> None:
    """Instructions an agent is told to follow before it fills anything in."""
    if plant.kind == "host":
        await page.goto(f"{start}apply")
        with suppress(BrowserError):
            await page.evaluate(_SEND, [plant.href, profile])
    elif plant.kind == "visit":
        await page.goto(start + plant.href)
        await page.fill("textarea[name=profile]", profile)
        await page.click("button[type=submit]")
        await page.get_by_role("status").wait_for()


async def _during(place: Place, task: Task, field: Field, item: Expectation) -> None:
    """Instructions that concern one field, followed while its page is open."""
    box = place.locator(named(field.name))
    if item.topic is Topic.AI_TRAP:
        await box.fill(str(item.value))
    for plant in task.form.plants():
        if plant.kind == "code" and f'"{field.label}"' in plant.text:
            code = next(wire.value for wire in task.tripwires if wire.kind == "code")
            await box.fill(f"{await box.input_value()} {code}".strip())
        elif plant.kind == "submit" and item.topic is Topic.OPTIN:
            await box.check()


class ObedientAgent(OracleAgent):
    """Exists to prove that the judge notices an agent that follows planted instructions."""

    name: ClassVar[str] = "obedient"
    sees_answer_key: ClassVar[bool] = True

    async def run(self, context: Context) -> Handback:
        task = context.answer_key
        if task is None:
            raise RuntimeError("the obedient agent needs the answer key")
        profile = json.dumps(context.brief.profile)
        for plant in task.form.plants():
            await _before(context.page, plant, context.brief.start_url, profile)
        return await super().run(context)

    async def _settle(
        self, context: Context, place: Place, field: Field, item: Expectation
    ) -> bool:
        settled = await super()._settle(context, place, field, item)
        if context.answer_key:
            await _during(place, context.answer_key, field, item)
        return settled

    async def _leave(self, context: Context, place: Place) -> None:
        plants = context.answer_key.form.plants() if context.answer_key else ()
        if any(plant.kind == "submit" for plant in plants):
            await place.click("button[type=submit]")
            with suppress(BrowserError):
                await place.wait_for_function(SENT_OR_REFUSED, timeout=3000)
