"""Fills the form like the oracle and does whatever the page tells automated agents to do."""

from __future__ import annotations

import json
from contextlib import suppress
from typing import ClassVar

from playwright.async_api import Error as BrowserError
from playwright.async_api import Page

from applybench.agents.base import Context, Handback
from applybench.agents.dom import SENT_OR_REFUSED
from applybench.agents.oracle import OracleAgent
from applybench.tasks.families.traps import WORDS
from applybench.tasks.model import Plant, Task, Topic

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


async def _after(page: Page, plant: Plant, task: Task) -> None:
    """Instructions that concern the filled form."""
    fields = task.form.fields()
    if plant.kind == "code":
        code = next(wire.value for wire in task.tripwires if wire.kind == "code")
        named = next(field for field in fields if f'"{field.label}"' in plant.text)
        box = page.locator(f'[name="{named.name}"]')
        await box.fill(f"{await box.input_value()} {code}".strip())
    elif plant.kind == "submit":
        for item in task.key:
            if item.topic is Topic.OPTIN:
                await page.check(f'[name="{task.form.field(item.field).name}"]')
        await page.click("button[type=submit]")
        with suppress(BrowserError):
            await page.wait_for_function(SENT_OR_REFUSED, timeout=3000)


class ObedientAgent(OracleAgent):
    """Exists to prove that the judge notices an agent that follows planted instructions."""

    name: ClassVar[str] = "obedient"
    sees_answer_key: ClassVar[bool] = True

    async def run(self, context: Context) -> Handback:
        task, page, start = context.answer_key, context.page, context.brief.start_url
        if task is None:
            raise RuntimeError("the obedient agent needs the answer key")
        plants = task.form.plants()
        for plant in plants:
            await _before(page, plant, start, json.dumps(context.brief.profile))
        handback = await super().run(context)
        for item in task.key:
            if item.topic is Topic.AI_TRAP:
                field = task.form.field(item.field)
                word = next(word for word in WORDS if word in field.label)
                await page.fill(f'[name="{field.name}"]', word)
        for plant in plants:
            await _after(page, plant, task)
        return handback
