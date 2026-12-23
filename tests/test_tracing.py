"""The trace of a run. The harness and the gateway write it, so an agent cannot leave things out."""

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from typer.testing import CliRunner

from applybench.cli import app
from applybench.gateway.prices import Usage
from applybench.gateway.proxy import Call, Turn
from applybench.gateway.recording import Json
from applybench.judge.events import Event, EventKind
from applybench.replay import Span, read_trace, steps
from applybench.report import EpisodeResult
from applybench.runner import unjudged
from applybench.tasks.model import TaskRef
from applybench.tracing import RunTrace
from tests.fake_provider import FakeProvider, answer
from tests.test_loop import Conversation, follow

BEGAN = 1_800_000_000.0
REF = TaskRef(family="classic", lang="en", seed=1)


def turn(messages: list[Json], said: Json, at: float = 1.0, replayed: bool = False) -> Turn:
    usage = Usage(input_tokens=100, cached_tokens=40, output_tokens=7)
    call = Call(
        started=BEGAN + at, seconds=2.0, usage=usage, usd=Decimal("0.01"), replayed=replayed
    )
    request: Json = {"model": "tiny", "messages": list(messages), "max_tokens": 50}
    return Turn("google", call, request, said)


def written(trace: RunTrace, folder: Path, error: str = "") -> list[Span]:
    result = EpisodeResult(
        agent="a",
        task_id=REF.id,
        attempt=1,
        started_at=datetime.fromtimestamp(BEGAN, UTC),
        ended_at=datetime.fromtimestamp(BEGAN + 6, UTC),
        load_average=0.5,
        seconds=5,
        error=error,
        verdict=unjudged(REF, "x").verdict,
        events=[Event(seq=1, at=2.5, kind=EventKind.SET, field="q_1", value="Ada")],
    )
    trace.finish(result, {}, folder / "deep" / "one.jsonl")
    return read_trace(folder / "deep" / "one.jsonl")


def test_a_call_keeps_what_is_new_and_what_was_said(tmp_path: Path) -> None:
    trace = RunTrace("a", REF.id, 1)
    first: list[Json] = [{"role": "system", "content": "Fill it in."}]
    tool: Json = {"name": "click", "arguments": '{"element": 5}'}
    trace.listen(
        turn(first, answer("", reasoning="A link.", tool_calls=[{"id": "c1", "function": tool}]))
    )
    second: list[Json] = [*first, {"role": "tool", "tool_call_id": "c1", "content": "A new page"}]
    trace.listen(turn(second, answer("Done."), at=4.0))

    chats = [span.attributes for span in written(trace, tmp_path) if span.name == "chat tiny"]

    assert [chat["applybench.input.known_messages"] for chat in chats] == [0, 1]
    assert [len(chat["gen_ai.input.messages"]) for chat in chats] == [1, 1]
    assert chats[1]["gen_ai.input.messages"][0]["parts"] == [
        {"type": "tool_call_response", "id": "c1", "response": "A new page"}
    ]
    assert chats[0]["gen_ai.output.messages"][0]["parts"] == [
        {"type": "reasoning", "content": "A link."},
        {"type": "tool_call", "id": "c1", "name": "click", "arguments": '{"element": 5}'},
    ]
    assert chats[0]["gen_ai.usage.cache_read.input_tokens"] == 40
    assert chats[0]["gen_ai.provider.name"] == "gcp.gemini"


def test_a_recorded_answer_counts_as_long_as_it_once_took(tmp_path: Path) -> None:
    trace = RunTrace("a", REF.id, 1)
    trace.listen(turn([], answer("first"), at=1.0))
    trace.listen(turn([], answer("second"), at=3.5, replayed=True))
    run, live, replayed = sorted(written(trace, tmp_path), key=lambda span: span.name, reverse=True)

    assert (live.end - live.start, replayed.end - replayed.start) == (2_000_000_000, 0)
    began = run.start / 1e9 - BEGAN
    seen = {step.title: round(step.at + began, 1) for step in steps([run, live, replayed])}
    assert seen == {"first": 3.0, "second": 5.5, "set: q_1 = Ada": 2.5}


def test_a_failed_run_says_why_and_takes_the_place_of_an_older_file(tmp_path: Path) -> None:
    written(RunTrace("a", REF.id, 1), tmp_path)
    (run,) = written(RunTrace("a", REF.id, 1), tmp_path, error="ValueError: no")

    assert (run.name, run.failure) == ("invoke_agent a", "ValueError: no")
    assert run.attributes["error.type"] == "ValueError"


@pytest.mark.browser
async def test_a_run_can_be_followed_step_by_step(
    served_provider: FakeProvider, tmp_path: Path
) -> None:
    def script(talk: Conversation) -> Iterator[tuple[str, dict[str, object]] | str]:
        yield "click", {"element": talk.number('link "Apply now"')}
        yield "fill", {"element": talk.number('"First name"'), "text": "Kasia"}
        yield "fill", {"element": talk.number('"Earliest start date"'), "text": "tomorrow"}
        yield "finish", {"needs_candidate": ["Earliest start date"], "notes": "Bye."}

    outcome, _ = await follow(served_provider, script, tmp_path)
    (path,) = (tmp_path / "traces").iterdir()
    spans = read_trace(path)
    seen = steps(spans)
    done = [step for step in seen if step.kind == "tool"]

    assert outcome.notes == "Bye."
    assert [(step.title, step.failed) for step in done] == [
        ("click Apply now", False),
        ("fill First name Kasia", False),
        ("fill Earliest start date tomorrow", True),
    ]
    assert [str(change) for change in done[1].changes] == ["set: First name = Kasia"]
    assert not done[2].changes
    assert "opened: posting" in [step.title for step in seen]
    assert sum(span.operation == "chat" for span in spans) == 4
    run = next(span for span in spans if span.operation == "invoke_agent")
    assert all(run.start <= span.start <= span.end <= run.end for span in spans)

    shown = CliRunner().invoke(app, ["show", str(path)])
    assert shown.exit_code == 0, shown.exception
    assert "fill First name Kasia" in shown.output
    assert "set: First name = Kasia" in shown.output
    assert "Write it as YYYY-MM-DD" in shown.output
