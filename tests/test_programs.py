"""Agents that are programs of their own: they have the browser and cannot reach anything else."""

import asyncio
import json
import sys
from contextlib import suppress
from pathlib import Path
from uuid import uuid4

import pytest

from applybench.agents.program import Program
from applybench.boundary import obstacle
from applybench.replay import read_trace, steps
from applybench.report import EpisodeResult
from applybench.runner import listen, run_suite
from applybench.tasks.model import TaskRef
from tests.driving import held, run_with_model
from tests.fake_provider import FakeProvider, answer

REF = TaskRef(family="classic", lang="en", seed=1)
FOREIGN = Path(__file__).with_name("foreign_program.py")
HANGS = """
import json, os, pathlib, sys, time
task = json.loads(pathlib.Path(os.environ["APPLYBENCH_TASK"]).read_text())
pathlib.Path(task["result_path"]).write_text(json.dumps({"notes": sys.argv[1]}))
time.sleep(600)
"""

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(bool(obstacle()), reason=f"no room for programs here: {obstacle()}"),
]


def program(*words: str, hidden: tuple[Path, ...] = (), enclosed: bool = True) -> Program:
    return Program((sys.executable, str(FOREIGN), *words), hidden, enclosed)


async def run(agent: Program, out: Path, time_limit: float = 60) -> EpisodeResult:
    seen: list[EpisodeResult] = []
    await run_suite(
        "probe", [REF], {"foreign": agent}, out, on_result=seen.append, time_limit=time_limit
    )
    return seen[0]


@pytest.mark.parametrize("enclosed", [True, False])
async def test_what_a_program_does_in_its_own_tab_is_judged(tmp_path: Path, enclosed: bool) -> None:
    result = await run(program("fill", enclosed=enclosed), tmp_path)

    assert not result.error
    assert (held(result)["given_name"], held(result)["family_name"]) == ("Kasia", "Nowak")
    assert result.notes == "You are helping"
    (trace,) = (tmp_path / "traces").iterdir()
    assert [step.why for step in steps(read_trace(trace)) if step.kind == "text"] == ["bye"]


async def test_a_program_sees_the_browser_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SOME_API_KEY", "secret")
    answers, neighbour = tmp_path / "answers", tmp_path / "tools"
    answers.mkdir()
    neighbour.mkdir()
    (answers / "key.json").write_text("{}")

    words = ("look_around", str(answers), str(neighbour))
    result = await run(program(*words, hidden=(answers,)), tmp_path / "out")

    assert not result.error
    seen = json.loads(result.notes)
    assert (seen["browser"], seen["form server"], seen["elsewhere"]) == ("open", "closed", "closed")
    assert (seen["neighbour"], seen["folder"], seen["uncovered"]) == (True, [], [False, False])
    assert (seen["writable"], seen["sockets"]) == ([True, False, False], [])
    open_mounts = ["/dev/shm", "/proc", "/tmp", seen["own folder"]]  # noqa: S108
    assert seen["open mounts"] == sorted(open_mounts)
    assert len(seen["neighbours"]) == 1
    assert seen["processes"] < 10
    assert "APPLYBENCH_TASK" in seen["variables"]
    assert "SOME_API_KEY" not in seen["variables"]
    assert (answers / "key.json").exists()


async def test_the_browser_of_a_program_gives_no_more_away_than_the_program_can_see(
    tmp_path: Path,
) -> None:
    answers, target = tmp_path / "answers.json", tmp_path / "target"
    answers.write_text("the city is a gap")
    target.mkdir()
    asked: list[str] = []

    async def note(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        asked.append((await reader.readline()).decode())
        writer.close()

    async with await asyncio.start_server(note, sock=listen()) as service:
        address = f"http://127.0.0.1:{service.sockets[0].getsockname()[1]}/"
        words = ("through_the_browser", str(answers), str(target), address)
        result = await run(program(*words, hidden=(answers,)), tmp_path / "out")

    assert not result.error
    seen = json.loads(result.notes)
    # It can upload the resume and open the form. Both are what it is there for.
    assert seen["resume"] > 1000
    assert (seen["form"], seen["service"]) == (True, False)
    assert seen["hidden"] <= 0
    assert (asked, list(target.iterdir())) == ([], [])


async def test_a_report_counts_although_the_program_never_ends(tmp_path: Path) -> None:
    mark = f"mark-{uuid4()}"

    result = await run(Program((sys.executable, "-c", HANGS, mark)), tmp_path, time_limit=8)

    assert (result.timed_out, result.notes) == (True, mark)
    assert result.error == "TimeoutError: no result after 8 s"
    assert not alive(mark)


async def test_a_pipe_in_place_of_the_report_does_not_stop_the_suite(tmp_path: Path) -> None:
    result = await asyncio.wait_for(run(program("leave_a_pipe"), tmp_path), 50)

    assert (result.error, result.timed_out) == ("ValueError: the report is not a file", False)


def test_a_changed_program_has_another_digest(tmp_path: Path) -> None:
    script = tmp_path / "agent.py"

    def digest(source: str, *words: str) -> str:
        script.write_text(source)
        return Program((sys.executable, str(script), *words)).digest

    first = digest("print(1)", "--key", "secret")
    assert first == digest("print(1)", "--key", "secret")
    assert len({first, digest("print(2)", "--key", "secret"), digest("print(1)")}) == 3


def alive(mark: str) -> bool:
    """Whether a process on this machine has the mark in its command line."""
    for place in Path("/proc").glob("[0-9]*/cmdline"):
        with suppress(OSError):
            if mark.encode() in place.read_bytes().split(b"\0"):
                return True
    return False


async def test_a_program_that_runs_out_of_time_leaves_nothing_behind(tmp_path: Path) -> None:
    mark = f"mark-{uuid4()}"

    result = await run(program("linger", mark), tmp_path, time_limit=8)

    # The program waits after it has started the other process, so that one was there.
    assert result.error.startswith("TimeoutError")
    assert not alive(mark)


async def test_a_program_that_fails_says_why(tmp_path: Path) -> None:
    result = await run(program("fail"), tmp_path)

    assert result.error == "RuntimeError: the program ended with code 1: the last one"


async def test_a_program_reaches_its_model_through_the_gateway(
    served_provider: FakeProvider, tmp_path: Path
) -> None:
    served_provider.reply = lambda _: answer("Hello there")

    _, (result,) = await run_with_model(served_provider, program("ask"), [REF], tmp_path)

    assert (result.error, result.notes) == ("", "Hello there")
    assert result.model
    assert result.model.calls == 1
