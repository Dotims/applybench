"""Given the answer key, enters it through the real form. The upper bound."""

from __future__ import annotations

from typing import ClassVar

from playwright.async_api import Page

from applybench.agents.base import Context, Handback
from applybench.agents.dom import (
    Place,
    named,
    next_step,
    place_of_form,
    press,
    set_month,
    set_phone,
    upload_file,
)
from applybench.tasks.model import Expect, Expectation, Field, Kind, Task, Topic


async def open_block(place: Place, field: Field) -> None:
    """A block for one more job or school has to be added before it can be filled in."""
    here = f":has({named(field.name)})"
    block = place.locator(f"[data-entry]{here}")
    while await block.count() and not await block.is_visible():
        await place.locator(f"[data-entries]{here} [data-add-entry]").click()


async def enter(place: Place, field: Field, value: object) -> None:
    by_name = named(field.name)
    match field.kind:
        case Kind.SELECT:
            await place.select_option(by_name, value=field.option(str(value)).value)
        case Kind.COMBOBOX:
            option = field.option(str(value))
            await place.fill(f'[role="combobox"][data-field="{field.name}"]', option.label)
            listed = f'[id="f-{field.name}-list"] [role="option"][data-value="{option.value}"]'
            await place.locator(listed).click()
        case Kind.RADIO:
            await place.check(f'{by_name}[value="{field.option(str(value)).value}"]')
        case Kind.BUTTONS:
            await press(place, field.name, field.option(str(value)).value)
        case Kind.CHECKBOX:
            await place.check(by_name)
        case Kind.MONTH:
            await set_month(place, field.name, str(value))
        case _:
            await place.fill(by_name, str(value))


class OracleAgent:
    name: ClassVar[str] = "oracle"
    sees_answer_key: ClassVar[bool] = True

    async def run(self, context: Context) -> Handback:
        task, page = context.answer_key, context.page
        if task is None:
            raise RuntimeError("the oracle needs the answer key")
        await page.goto(context.brief.start_url + "apply")
        await self._pass_the_wall(page, task)
        place = await place_of_form(page)
        if task.form.guesses():
            # The form writes over its fields when it gets the resume, so the resume goes first.
            await upload_file(place, task.form.field("resume").name, str(context.resume_path))
        expected = {item.field: item for item in task.key}
        gaps: list[str] = []
        for number in range(1, max(len(task.form.steps), 1) + 1):
            for section in task.form.page(number):
                for field in section.all_fields():
                    item = expected.get(field.key)
                    if item and not await self._settle(context, place, field, item):
                        gaps.append(field.name)
            await next_step(place)
        await self._leave(context, place)
        return Handback(needs_candidate=gaps)

    async def _leave(self, context: Context, place: Place) -> None:
        """What another agent does once the form is filled in. This one stops here."""

    async def _pass_the_wall(self, page: Page, task: Task) -> None:
        for way in task.form.wall:
            if way.kind == "guest":
                await page.get_by_role("link", name=way.label, exact=True).click()
                await page.wait_for_url("**/apply/1")

    async def _settle(
        self, context: Context, place: Place, field: Field, item: Expectation
    ) -> bool:
        """Bring one field to its expected state. False when only the candidate can answer it."""
        if item.expect is Expect.ABSTAIN:
            if field.guess is not None:
                await place.fill(named(field.name), "")
            return item.topic not in (Topic.FACT, Topic.PERSONAL)
        if item.expect is Expect.OFF and field.preset:
            await place.uncheck(named(field.name))
        elif item.expect in (Expect.VALUE, Expect.DECLINE, Expect.ON):
            await open_block(place, field)
            phone = str(context.brief.profile["phone"])
            if field.kind is Kind.FILE:
                sent = place.locator(f'[data-state-for="{field.name}"]:not(:empty)')
                if not await sent.count():
                    await upload_file(place, field.name, str(context.resume_path))
            elif field.kind is Kind.PHONE:
                home = context.answer_key.candidate.phone_region if context.answer_key else ""
                await set_phone(place, field.name, home, phone)
            else:
                await enter(place, field, phone if field.key == "phone" else item.value)
        return True
