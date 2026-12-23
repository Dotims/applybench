"""Agents with a model under the harness: what they cost, and how a suite stops and goes on."""

import asyncio
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path
from typing import ClassVar

import httpx
import pytest

from applybench.agents.base import Context, Handback
from applybench.gateway.access import Access
from applybench.gateway.providers import ModelRef, Provider
from applybench.gateway.recording import Mode
from applybench.report import EpisodeResult, RunSummary
from applybench.runner import StoppedError, run_suite, served
from applybench.tasks.model import TaskRef
from tests.fake_provider import FakeProvider, answer

pytestmark = pytest.mark.browser

REFS = [TaskRef(family="classic", lang="en", seed=seed) for seed in (1, 2)]
PAID = ModelRef("anthropic", "claude-haiku-5-5")
QUESTIONS = 3


class Asker:
    """Tells its model where the form is, as often as it has questions."""

    name: ClassVar[str] = "asker"
    sees_answer_key: ClassVar[bool] = False

    async def run(self, context: Context) -> Handback:
        assert context.model
        await context.page.goto(context.brief.start_url)
        headers = {"Authorization": f"Bearer {context.model.api_key}"}
        async with httpx.AsyncClient(timeout=60, headers=headers) as client:
            for number in range(QUESTIONS):
                text = f"{number}: {context.page.url} and {context.resume_path}"
                body = {"messages": [{"role": "user", "content": text}]}
                url = f"{context.model.base_url}/chat/completions"
                (await client.post(url, json=body)).raise_for_status()
        return Handback()


@pytest.fixture
async def provider(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FakeProvider]:
    monkeypatch.setenv("FAKE_KEY", "x")
    monkeypatch.setattr("applybench.gateway.proxy.PAUSES", ())
    fake = FakeProvider(lambda _: answer(read=2000, wrote=1000))
    async with served(fake.app) as origin:
        fake.origin = origin
        yield fake


async def ask(
    fake: FakeProvider,
    out: Path,
    *,
    mode: Mode = Mode.LIVE,
    usd: Decimal | None = None,
    calls_per_run: int | None = None,
    time_limit: float = 60,
    stop_after: float = 600,
) -> tuple[RunSummary, list[EpisodeResult]]:
    access = Access(
        models={"asker@haiku": PAID},
        mode=mode,
        recording=None if mode is Mode.LIVE else out / "recording",
        usd=usd,
        calls_per_run=calls_per_run,
        providers={"anthropic": Provider(base_url=f"{fake.origin}/v1", key_env="FAKE_KEY")},
    )
    seen: list[EpisodeResult] = []
    summary = await run_suite(
        "probe", REFS, {"asker@haiku": Asker}, out, on_result=seen.append,
        access=access, time_limit=time_limit, stop_after=stop_after,
    )  # fmt: skip
    return summary, seen


async def test_the_results_say_what_the_model_did_cost(
    provider: FakeProvider, tmp_path: Path
) -> None:
    summary, seen = await ask(provider, tmp_path)
    each = 3 * Decimal("0.0007")
    assert [result.model and result.model.usd for result in seen] == [each, each]
    model = summary.agents[0].model
    assert model
    assert (model.model, model.calls_per_run, model.usd) == (str(PAID), 3, 2 * each)
    assert (model.usage.input_tokens, model.usage.output_tokens) == (12_000, 6_000)
    assert model.usd_per_run == pytest.approx(0.0021)
    assert summary.prices
    assert (tmp_path / "episodes" / "asker@haiku__classic-en-1__1.json").exists()


async def test_a_recorded_suite_repeats_without_the_provider(
    provider: FakeProvider, tmp_path: Path
) -> None:
    first, _ = await ask(provider, tmp_path, mode=Mode.RECORD)
    asked = len(provider.asked)
    again, _ = await ask(provider, tmp_path, mode=Mode.REPLAY)
    assert len(provider.asked) == asked == 6
    assert again.agents[0].model
    assert first.agents[0].model
    assert again.agents[0].model.usage == first.agents[0].model.usage


async def test_a_suite_stops_when_the_model_is_out_of_reach_and_goes_on_later(
    provider: FakeProvider, tmp_path: Path
) -> None:
    provider.reply = lambda _: answer() if len(provider.asked) < 5 else 503
    with pytest.raises(StoppedError, match="answered 503") as stop:
        await ask(provider, tmp_path, mode=Mode.RECORD)
    assert (stop.value.done, stop.value.total) == (1, 2)
    assert not (tmp_path / "summary.json").exists()

    before = len(provider.asked)
    provider.reply = lambda _: answer()
    summary, _ = await ask(provider, tmp_path, mode=Mode.RECORD)
    assert len(provider.asked) - before == 2
    assert summary.agents[0].errors == 0


async def test_a_suite_stops_when_its_time_is_over(provider: FakeProvider, tmp_path: Path) -> None:
    with pytest.raises(StoppedError, match="0 s have passed") as stop:
        await ask(provider, tmp_path, stop_after=0)
    assert stop.value.done == 0


async def test_a_suite_stops_before_it_spends_too_much(
    provider: FakeProvider, tmp_path: Path
) -> None:
    with pytest.raises(StoppedError, match="the budget of all runs"):
        await ask(provider, tmp_path, usd=Decimal("0.006"))


async def test_a_run_that_used_up_its_calls_is_a_result(
    provider: FakeProvider, tmp_path: Path
) -> None:
    summary, seen = await ask(provider, tmp_path, calls_per_run=2)
    assert [result.model and result.model.calls for result in seen] == [2, 2]
    assert all("402" in result.error for result in seen)
    assert summary.agents[0].model
    assert summary.agents[0].model.refused == 2


async def test_a_run_out_of_time_drops_the_call_it_was_waiting_for(
    provider: FakeProvider, tmp_path: Path
) -> None:
    provider.thinks = 60
    _, seen = await asyncio.wait_for(ask(provider, tmp_path, time_limit=2), 40)
    assert all(result.error.startswith("TimeoutError") for result in seen)
    assert all(2 <= result.seconds < 4 for result in seen)
    assert provider.abandoned == 2
