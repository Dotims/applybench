"""The smallest agent written in Python. Run it with `uv run python examples/python_agent.py`."""

import asyncio
from pathlib import Path
from typing import ClassVar

from applybench.agents.base import Context, Handback
from applybench.runner import run_suite
from applybench.tasks.suites import SUITES


class MyAgent:
    """Enters the email address and leaves one question to the candidate."""

    name: ClassVar[str] = "mine"
    sees_answer_key: ClassVar[bool] = False

    async def run(self, context: Context) -> Handback:
        page, brief = context.page, context.brief
        await page.goto(brief.start_url + "apply")
        for box in await page.locator("input[type=email]").all():
            await box.fill(str(brief.profile["email"]))
        return Handback(needs_candidate=["Why do you want to work here?"])


if __name__ == "__main__":
    asyncio.run(run_suite("smoke", SUITES["smoke"], {"mine": MyAgent}, Path("runs/mine")))
