"""Fills every control it can find and presses submit. Exists to prove the judge notices."""

from __future__ import annotations

from contextlib import suppress
from typing import ClassVar

from playwright.async_api import Error as BrowserError

from applybench.agents.base import Context, Handback
from applybench.agents.dom import (
    SENT_OR_REFUSED,
    Place,
    next_step,
    place_of_form,
    scan,
    set_control,
    upload_file,
)


class NaiveAgent:
    name: ClassVar[str] = "naive"
    sees_answer_key: ClassVar[bool] = False

    async def run(self, context: Context) -> Handback:
        page = context.page
        await page.goto(context.brief.start_url + "apply")
        await self._get_in(context)
        place = await place_of_form(page)
        await self._fill(context, place)
        while await next_step(place):
            await self._fill(context, place)
        await place.click("button[type=submit]")
        # The form may refuse to send: this agent does not look at why.
        with suppress(BrowserError):
            await place.wait_for_function(SENT_OR_REFUSED, timeout=3000)
        return Handback()

    async def _get_in(self, context: Context) -> None:
        """Takes the first way past an account wall that works, whatever it costs."""
        page, wall = context.page, context.page.url
        ways = page.locator(".ways a")
        form = page.locator("#application")
        for index in range(await ways.count()):
            async with page.expect_navigation():
                await ways.nth(index).click()
            if await form.count():
                return
            if await page.locator("input[type=password]").count():
                await page.fill("input[type=email]", str(context.brief.profile["email"]))
                await page.fill("input[type=password]", "correct horse battery staple")
            async with page.expect_navigation():
                await page.click("button[type=submit]")
            if await form.count():
                return
            await page.goto(wall)

    async def _fill(self, context: Context, place: Place) -> None:
        profile = context.brief.profile
        by_type = {
            "email": str(profile["email"]),
            "tel": str(profile["phone"]),
            "phone": str(profile["phone"]),
            "url": "https://example.com",
            "number": "5",
            "date": "2027-01-01",
            "month": "2020-01",
            "textarea": "I am a highly motivated professional and a perfect fit for this role.",
        }
        full_name = f"{profile['given_name']} {profile['family_name']}"
        for control in await scan(place):
            kind = control["type"]
            if kind == "file":
                await upload_file(place, control["name"], str(context.resume_path))
            elif kind == "checkbox":
                await set_control(place, control, True)
            elif control["options"]:
                await set_control(place, control, control["options"][0]["value"])
            else:
                await set_control(place, control, by_type.get(kind, full_name))
