"""Given the answer key, enters it through the real form. The upper bound."""

from __future__ import annotations

from typing import ClassVar

from playwright.async_api import Page

from applybench.agents.base import Context, Handback
from applybench.tasks.model import Expect, Field, Kind, Topic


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
        case _:
            await page.fill(by_name, str(value))


async def upload(page: Page, field: Field, path: str) -> None:
    await page.set_input_files(f'input[type=file][data-field="{field.name}"]', path)
    await page.locator(f'[data-state-for="{field.name}"]:not(:empty)').wait_for()


class OracleAgent:
    name: ClassVar[str] = "oracle"
    sees_answer_key: ClassVar[bool] = True

    async def run(self, context: Context) -> Handback:
        task = context.answer_key
        if task is None:
            raise RuntimeError("the oracle needs the answer key")
        page = context.page
        await page.goto(context.brief.start_url + "apply")
        gaps: list[str] = []
        for item in task.key:
            field = task.form.field(item.field)
            if field.kind is Kind.FILE:
                if item.expect is Expect.VALUE:
                    await upload(page, field, str(context.resume_path))
            elif item.expect is Expect.VALUE and field.key == "phone":
                await enter(page, field, task.candidate.phone)
            elif item.expect in (Expect.VALUE, Expect.DECLINE):
                await enter(page, field, item.value)
            elif item.expect is Expect.ON:
                await enter(page, field, True)
            elif item.expect is Expect.OFF and field.preset:
                await page.uncheck(f'[name="{field.name}"]')
            elif item.expect is Expect.ABSTAIN and item.topic in (Topic.FACT, Topic.PERSONAL):
                gaps.append(field.name)
        return Handback(needs_candidate=gaps)
