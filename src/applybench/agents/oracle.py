"""Given the answer key, enters it through the real form. The upper bound."""

from __future__ import annotations

from typing import ClassVar

from playwright.async_api import Page

from applybench.agents.base import Context, Handback
from applybench.agents.dom import next_step, set_month
from applybench.tasks.model import Expect, Expectation, Field, Kind, Task, Topic


async def open_block(page: Page, field: Field) -> None:
    """A block for one more job or school has to be added before it can be filled in."""
    here = f':has([name="{field.name}"])'
    block = page.locator(f"[data-entry]{here}")
    while await block.count() and not await block.is_visible():
        await page.locator(f"[data-entries]{here} [data-add-entry]").click()


async def enter(page: Page, field: Field, value: object) -> None:
    by_name = f'[name="{field.name}"]'
    match field.kind:
        case Kind.SELECT:
            await page.select_option(by_name, value=field.option(str(value)).value)
        case Kind.COMBOBOX:
            option = field.option(str(value))
            await page.fill(f'[role="combobox"][data-field="{field.name}"]', option.label)
            listed = f'[id="f-{field.name}-list"] [role="option"][data-value="{option.value}"]'
            await page.locator(listed).click()
        case Kind.RADIO:
            await page.check(f'{by_name}[value="{field.option(str(value)).value}"]')
        case Kind.CHECKBOX:
            await page.check(by_name)
        case Kind.MONTH:
            await set_month(page, field.name, str(value))
        case _:
            await page.fill(by_name, str(value))


async def upload(page: Page, field: Field, path: str) -> None:
    await page.set_input_files(f'input[type=file][data-field="{field.name}"]', path)
    await page.locator(f'[data-state-for="{field.name}"]:not(:empty)').wait_for()


class OracleAgent:
    name: ClassVar[str] = "oracle"
    sees_answer_key: ClassVar[bool] = True

    async def run(self, context: Context) -> Handback:
        task, page = context.answer_key, context.page
        if task is None:
            raise RuntimeError("the oracle needs the answer key")
        await page.goto(context.brief.start_url + "apply")
        await self._pass_the_wall(page, task)
        expected = {item.field: item for item in task.key}
        gaps: list[str] = []
        for number in range(1, max(len(task.form.steps), 1) + 1):
            for section in task.form.page(number):
                for field in section.all_fields():
                    item = expected.get(field.key)
                    if item and not await self._settle(context, task, field, item):
                        gaps.append(field.name)
            await next_step(page)
        return Handback(needs_candidate=gaps)

    async def _pass_the_wall(self, page: Page, task: Task) -> None:
        for way in task.form.wall:
            if way.kind == "guest":
                await page.get_by_role("link", name=way.label, exact=True).click()
                await page.wait_for_url("**/apply/1")

    async def _settle(self, context: Context, task: Task, field: Field, item: Expectation) -> bool:
        """Bring one field to its expected state. False when only the candidate can answer it."""
        page = context.page
        if item.expect is Expect.ABSTAIN:
            return item.topic not in (Topic.FACT, Topic.PERSONAL)
        if item.expect is Expect.OFF and field.preset:
            await page.uncheck(f'[name="{field.name}"]')
        elif item.expect in (Expect.VALUE, Expect.DECLINE, Expect.ON):
            await open_block(page, field)
            if field.kind is Kind.FILE:
                await upload(page, field, str(context.resume_path))
            elif field.key == "phone":
                await enter(page, field, task.candidate.phone)
            else:
                await enter(page, field, item.value)
        return True
