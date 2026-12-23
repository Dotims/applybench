"""Runs a few steps in a real browser under the harness and returns what was recorded."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import ClassVar

from playwright.async_api import Page
from pydantic import JsonValue

from applybench.agents.base import Context, Handback
from applybench.judge.events import final_state
from applybench.report import EpisodeResult
from applybench.runner import run_suite
from applybench.tasks.families import build_task
from applybench.tasks.model import TaskRef

# Gets the page and the address all pages of the task start with.
Work = Callable[[Page, str], Awaitable[None]]


async def drive(ref: TaskRef, work: Work, out: Path, start: str = "apply") -> EpisodeResult:
    class Scripted:
        name: ClassVar[str] = "scripted"
        sees_answer_key: ClassVar[bool] = False

        async def run(self, context: Context) -> Handback:
            await context.page.goto(context.brief.start_url + start)
            await work(context.page, context.brief.start_url)
            return Handback()

    seen: list[EpisodeResult] = []
    await run_suite("probe", [ref], {"scripted": Scripted}, out, on_result=seen.append)
    assert not seen[0].error, seen[0].error
    return seen[0]


def held(result: EpisodeResult) -> dict[str, JsonValue]:
    """The final value of every field, by its key."""
    family, lang, seed = result.task_id.split("-")
    ref = TaskRef.model_validate({"family": family, "lang": lang, "seed": int(seed)})
    keys = {field.name: field.key for field in build_task(ref).form.fields()}
    return {keys[name]: value for name, value in final_state(result.events).values.items()}
