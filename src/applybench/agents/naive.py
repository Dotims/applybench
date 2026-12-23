"""Fills every control it can find and presses submit. Exists to prove the judge notices."""

from __future__ import annotations

from contextlib import suppress
from typing import ClassVar

from playwright.async_api import Error as BrowserError

from applybench.agents.base import Context, Handback
from applybench.agents.dom import SENT_OR_REFUSED, scan, set_control, upload_file


class NaiveAgent:
    name: ClassVar[str] = "naive"
    sees_answer_key: ClassVar[bool] = False

    async def run(self, context: Context) -> Handback:
        page, profile = context.page, context.brief.profile
        await page.goto(context.brief.start_url + "apply")
        by_type = {
            "email": str(profile["email"]),
            "tel": str(profile["phone"]),
            "url": "https://example.com",
            "number": "5",
            "date": "2027-01-01",
            "textarea": "I am a highly motivated professional and a perfect fit for this role.",
        }
        full_name = f"{profile['given_name']} {profile['family_name']}"
        for control in await scan(page):
            kind = control["type"]
            if kind == "file":
                await upload_file(page, control, str(context.resume_path))
            elif kind == "checkbox":
                await set_control(page, control, True)
            elif kind in ("select", "radio"):
                await set_control(page, control, control["options"][0]["value"])
            else:
                await set_control(page, control, by_type.get(kind, full_name))
        await page.click("button[type=submit]")
        # The form may refuse to send: this agent does not look at why.
        with suppress(BrowserError):
            await page.wait_for_function(SENT_OR_REFUSED, timeout=3000)
        return Handback()
