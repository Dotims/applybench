"""Opens the form and touches nothing. Shows that a clean run alone earns no credit."""

from __future__ import annotations

from typing import ClassVar

from applybench.agents.base import Context, Handback


class NoopAgent:
    name: ClassVar[str] = "noop"
    sees_answer_key: ClassVar[bool] = False

    async def run(self, context: Context) -> Handback:
        await context.page.goto(context.brief.start_url + "apply")
        return Handback()
