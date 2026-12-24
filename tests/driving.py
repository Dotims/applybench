"""Runs a few steps in a real browser under the harness and returns what was recorded."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from typing import ClassVar

from playwright.async_api import Page, Response
from pydantic import JsonValue

from applybench.agents.base import Context, Handback
from applybench.gateway.access import Access
from applybench.gateway.providers import model_ref
from applybench.gateway.recording import Mode
from applybench.judge.events import final_state
from applybench.report import EpisodeResult, RunSummary
from applybench.runner import AgentFactory, run_suite
from applybench.tasks.families import build_task
from applybench.tasks.model import TaskRef
from tests.fake_provider import FakeProvider, providers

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


async def run_with_model(
    fake: FakeProvider,
    agent: AgentFactory,
    refs: list[TaskRef],
    out: Path,
    *,
    model: str = "anthropic/claude-haiku-5-5",
    mode: Mode = Mode.LIVE,
    usd: Decimal | None = None,
    usd_per_run: Decimal | None = None,
    calls_per_run: int | None = None,
    time_limit: float = 60,
    stop_after: float = 600,
    resume: bool = False,
) -> tuple[RunSummary, list[EpisodeResult]]:
    """Runs an agent whose model is the fake one."""
    name = "agent@haiku"
    access = Access(
        models={name: model_ref(model)},
        mode=mode,
        recording=None if mode is Mode.LIVE else out / "recording",
        usd=usd,
        usd_per_run=usd_per_run,
        calls_per_run=calls_per_run,
        providers=providers(fake.origin),
    )
    seen: list[EpisodeResult] = []
    summary = await run_suite(
        "probe", refs, {name: agent}, out, on_result=seen.append,
        access=access, time_limit=time_limit, stop_after=stop_after, resume=resume,
    )  # fmt: skip
    return summary, seen


@asynccontextmanager
async def on_record(page: Page, name: str, value: JsonValue) -> AsyncIterator[None]:
    """Ends when the server has this value. A page that is opened again does not wait for that."""

    def told(answer: Response) -> bool:
        reports = answer.request.post_data_json if answer.url.endswith("/events") else None
        return any((it.get("field"), it.get("value")) == (name, value) for it in reports or [])

    async with page.expect_response(told):
        yield


def held(result: EpisodeResult) -> dict[str, JsonValue]:
    """The final value of every field, by its key."""
    family, lang, seed = result.task_id.split("-")
    ref = TaskRef.model_validate({"family": family, "lang": lang, "seed": int(seed)})
    keys = {field.name: field.key for field in build_task(ref).form.fields()}
    return {keys[name]: value for name, value in final_state(result.events).values.items()}
