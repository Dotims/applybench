"""Agents with a model under the harness: what they cost, and how a suite stops and goes on."""

import asyncio
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest
from playwright.async_api import Error as BrowserError

from applybench import runner
from applybench.agents.base import Context, Handback
from applybench.gateway.recording import Mode
from applybench.report import EpisodeResult, RunSummary
from applybench.runner import StoppedError
from applybench.tasks.model import TaskRef
from tests.driving import run_with_model
from tests.fake_provider import FakeProvider, answer

pytestmark = pytest.mark.browser

REFS = [TaskRef(family="classic", lang="en", seed=seed) for seed in (1, 2)]
QUESTIONS = 3
# What the answers to the questions of one run cost. The highest price of one lies in between.
EACH = QUESTIONS * Decimal("0.0007")
LOW, HIGH = Decimal("0.0043"), Decimal("0.0045")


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
def provider(served_provider: FakeProvider) -> FakeProvider:
    served_provider.reply = lambda _: answer(read=2000, wrote=1000)
    return served_provider


async def ask(
    fake: FakeProvider, out: Path, **options: Any
) -> tuple[RunSummary, list[EpisodeResult]]:
    return await run_with_model(fake, Asker, REFS, out, **options)


async def test_the_results_say_what_the_model_did_cost(
    provider: FakeProvider, tmp_path: Path
) -> None:
    summary, seen = await ask(provider, tmp_path)
    assert [result.model and result.model.usd for result in seen] == [EACH, EACH]
    model = summary.agents[0].model
    assert model
    assert (model.model, model.calls_per_run, model.usd) == (
        "anthropic/claude-haiku-5-5",
        3,
        2 * EACH,
    )
    assert (model.usage.input_tokens, model.usage.output_tokens) == (12_000, 6_000)
    assert model.usd_per_run == pytest.approx(0.0021)
    assert summary.paid_usd == 2 * EACH
    assert summary.prices
    assert (tmp_path / "episodes" / "agent@haiku__classic-en-1__1.json").exists()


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
    assert (first.answers, first.agents[0].model.replayed) == ("record", 0)
    assert (again.answers, again.agents[0].model.replayed) == ("replay", 6)
    # What the answers once cost is said, but nobody has paid for them again.
    assert again.agents[0].model.usd == first.paid_usd == 2 * EACH
    assert again.paid_usd == 0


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


async def test_the_cap_of_a_suite_holds_over_all_its_sittings(
    provider: FakeProvider, tmp_path: Path
) -> None:
    for _ in range(2):
        with pytest.raises(StoppedError, match="the budget of all runs") as stop:
            await ask(provider, tmp_path, usd=EACH + LOW, resume=True)
        # The second sitting has nothing left to spend.
        assert (stop.value.done, len(provider.asked)) == (1, 3)

    summary, seen = await ask(provider, tmp_path, usd=2 * EACH + HIGH, resume=True)
    assert [result.task_id for result in seen] == [REFS[1].id]
    assert (len(provider.asked), summary.paid_usd) == (6, 2 * EACH)


class Unlucky(Asker):
    """Loses the form right after its questions, as long as its luck is bad."""

    name: ClassVar[str] = "unlucky"
    bad_luck: ClassVar[Iterator[bool]] = iter(())

    async def run(self, context: Context) -> Handback:
        await super().run(context)
        if next(self.bad_luck, False):
            await context.page.route("**/apply", lambda route: route.abort())
            await context.page.goto(context.brief.start_url + "apply")
        return Handback()


async def unlucky(
    monkeypatch: pytest.MonkeyPatch, fake: FakeProvider, out: Path, **options: Any
) -> tuple[RunSummary, EpisodeResult]:
    """One form, whose first try is lost to trouble on this machine."""
    monkeypatch.setattr(runner, "DROPPED", "net::ERR_FAILED")
    monkeypatch.setattr(Unlucky, "bad_luck", iter([True]))
    summary, (result,) = await run_with_model(fake, Unlucky, REFS[:1], out, **options)
    return summary, result


async def test_a_try_that_does_not_count_was_paid_for(
    monkeypatch: pytest.MonkeyPatch, provider: FakeProvider, tmp_path: Path
) -> None:
    summary, result = await unlucky(monkeypatch, provider, tmp_path)

    assert (result.restarts, result.model and result.model.usd) == (1, EACH)
    assert summary.paid_usd == 2 * EACH


async def test_all_tries_of_one_form_share_its_cap(
    monkeypatch: pytest.MonkeyPatch, provider: FakeProvider, tmp_path: Path
) -> None:
    enough_for_one = 2 * EACH / QUESTIONS + HIGH
    summary, result = await unlucky(monkeypatch, provider, tmp_path, usd_per_run=enough_for_one)

    # The agent had less money than it was promised, so nobody blames it.
    assert result.lost
    assert "an earlier try had used up part" in result.error
    assert (summary.lost, summary.agents) == ({"agent@haiku": 1}, [])
    assert summary.paid_usd <= enough_for_one


async def test_a_run_the_harness_could_not_finish_still_says_what_it_did_cost(
    monkeypatch: pytest.MonkeyPatch, provider: FakeProvider, tmp_path: Path
) -> None:
    async def broken(*_: object) -> str:
        raise BrowserError("the browser is gone")

    monkeypatch.setattr(runner, "_flush", broken)
    summary, seen = await ask(provider, tmp_path)

    assert all("could not carry out the run" in result.error for result in seen)
    assert [result.model and result.model.usd for result in seen] == [EACH, EACH]
    (row,) = summary.agents
    assert (row.errors, row.ready_rate, row.model and row.model.usd) == (2, 0, 2 * EACH)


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
    summary, seen = await asyncio.wait_for(ask(provider, tmp_path, time_limit=2), 90)
    assert all(result.error.startswith("TimeoutError") for result in seen)
    assert all(result.timed_out and 2 <= result.seconds < 4 for result in seen)
    assert provider.abandoned == 2
    (row,) = summary.agents
    assert row.model
    assert (row.timeouts, row.errors, row.model.calls_per_run) == (2, 2, 0)
    # The provider may have worked and charged for it.
    assert 0 < row.model.unsettled == summary.paid_usd < 2 * HIGH
