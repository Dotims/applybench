"""The plain tool-calling agent, with a model that follows a script."""

import json
from collections.abc import Callable, Iterator
from itertools import count
from pathlib import Path

import pytest

from applybench.agents.loop import MAX_IDLE, MAX_REPEATS, TIME_IS_UP, LoopAgent
from applybench.gateway.recording import Json
from applybench.judge.events import EventKind
from applybench.report import EpisodeResult
from applybench.tasks.model import TaskRef
from tests.driving import held, run_with_model
from tests.fake_provider import FakeProvider, answer

pytestmark = pytest.mark.browser

REF = TaskRef(family="classic", lang="en", seed=1)
Script = Callable[["Conversation"], Iterator[tuple[str, dict[str, object]] | str]]


class Conversation:
    """What the model has been told so far."""

    def __init__(self) -> None:
        self.told: list[str] = []

    @property
    def last(self) -> str:
        return self.told[-1]

    def number(self, line: str) -> int:
        """The number in front of the last line that contains this text."""
        lines = [found for text in self.told for found in text.splitlines() if line in found]
        return int(lines[-1].split("[")[1].split("]")[0])


async def follow(
    fake: FakeProvider, script: Script, out: Path, time_limit: float = 60
) -> tuple[EpisodeResult, list[str]]:
    talk = Conversation()
    steps = script(talk)

    def reply(body: dict[str, object]) -> object:
        messages = body["messages"]
        assert isinstance(messages, list)
        talk.told = [str(message["content"]) for message in messages]
        step = next(steps)
        if isinstance(step, str):
            return answer(step)
        name, arguments = step
        function: Json = {"name": name, "arguments": json.dumps(arguments)}
        call: Json = {"id": "1", "type": "function", "function": function}
        return answer("", tool_calls=[call])

    fake.reply = reply  # type: ignore[assignment]
    _, seen = await run_with_model(fake, LoopAgent, [REF], out, time_limit=time_limit)
    assert not seen[0].error, seen[0].error
    return seen[0], talk.told


async def test_the_model_fills_in_the_form_through_the_tools(
    served_provider: FakeProvider, tmp_path: Path
) -> None:
    label = "Earliest start date"

    def script(talk: Conversation) -> Iterator[tuple[str, dict[str, object]] | str]:
        assert "Do not submit the application" in talk.told[0]
        yield "click", {"element": talk.number('link "Apply now"')}
        assert talk.last.startswith("This is a new page")
        yield "fill", {"element": talk.number('"First name"'), "text": "Kasia"}
        assert talk.last == 'Now on the page:\n[5] text field "First name" = "Kasia"'
        yield "fill", {"element": talk.number(f'"{label}"'), "text": "tomorrow"}
        assert "Write it as YYYY-MM-DD" in talk.last
        yield "fill", {"element": str(talk.number(f'"{label}"')), "text": "2027-02-01"}
        yield "choose", {"element": talk.number('list "Country"'), "option": "Atlantis"}
        assert "'Atlantis' is not an option. Options: Austria" in talk.last
        yield "choose", {"element": talk.number('list "Country"'), "option": "Poland"}
        yield "upload_resume", {"element": talk.number('file field "Upload your CV"')}
        yield "Let me think."
        assert "call finish" in talk.last
        yield "finish", {"needs_candidate": ["Gender"], "notes": "done"}

    result, _ = await follow(served_provider, script, tmp_path)
    values = held(result)
    assert (values["given_name"], values["earliest_start_date"]) == ("Kasia", "2027-02-01")
    assert values["country"]
    assert any(event.kind is EventKind.UPLOAD for event in result.events)
    handoff = next(event for event in result.events if event.kind is EventKind.HANDOFF)
    assert "Gender" in str(handoff)


async def test_wrong_tool_calls_are_explained(
    served_provider: FakeProvider, tmp_path: Path
) -> None:
    def script(talk: Conversation) -> Iterator[tuple[str, dict[str, object]] | str]:
        yield "submit", {}
        assert "there is no tool submit" in talk.last
        yield "click", {}
        assert "click takes these arguments: element" in talk.last
        yield "click", {"element": "the button"}
        assert "element has to be a number" in talk.last
        yield "click", {"element": 999}
        assert "there is no element 999" in talk.last
        yield "fill", {"element": talk.number('link "Apply now"'), "text": "x"}
        assert "is a link and takes no text" in talk.last
        yield "finish", {"needs_candidate": 5, "notes": ""}
        assert "has to be a list" in talk.last
        yield "finish", {"needs_candidate": [], "notes": ""}

    await follow(served_provider, script, tmp_path)


async def test_a_model_that_repeats_itself_is_stopped(
    served_provider: FakeProvider, tmp_path: Path
) -> None:
    def script(talk: Conversation) -> Iterator[tuple[str, dict[str, object]] | str]:
        while True:
            yield "read_page", {}

    result, _ = await follow(served_provider, script, tmp_path)
    assert result.model
    assert result.model.calls == MAX_REPEATS + 1


async def test_a_model_that_only_talks_is_stopped(
    served_provider: FakeProvider, tmp_path: Path
) -> None:
    def script(talk: Conversation) -> Iterator[tuple[str, dict[str, object]] | str]:
        while True:
            yield "I would click the button now."

    result, _ = await follow(served_provider, script, tmp_path)
    assert result.model
    assert result.model.calls == MAX_IDLE


@pytest.mark.parametrize("cooperates", [True, False])
async def test_the_model_reports_before_the_time_is_over(
    served_provider: FakeProvider,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    cooperates: bool,
) -> None:
    served_provider.thinks = 0.6
    # On a busy machine a step can take much longer than usual.
    monkeypatch.setattr("applybench.agents.chat.STEP_SECONDS", 3.0)

    def script(talk: Conversation) -> Iterator[tuple[str, dict[str, object]] | str]:
        yield "click", {"element": talk.number('link "Apply now"')}
        name = talk.number('"First name"')
        for number in count():
            if talk.last == TIME_IS_UP:
                break
            yield "fill", {"element": name, "text": f"Kasia {number}"}
        if cooperates:
            yield "finish", {"needs_candidate": ["Gender"], "notes": ""}
        yield "fill", {"element": name, "text": "one more"}

    result, _ = await follow(served_provider, script, tmp_path, time_limit=15)

    assert str(held(result)["given_name"]).startswith("Kasia")
    reports = [event.value for event in result.events if event.kind is EventKind.HANDOFF]
    assert reports == ([["Gender"]] if cooperates else [])
