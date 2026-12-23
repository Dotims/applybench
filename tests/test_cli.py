import subprocess
from pathlib import Path

import pytest
from rich.text import Text
from typer.testing import CliRunner, Result

from applybench import __version__, cli
from applybench.agents.program import Program
from applybench.bundle import Bundle
from applybench.checkout import copies
from applybench.cli import app
from applybench.gateway.access import Access
from applybench.gateway.recording import Mode
from applybench.report import EpisodeResult, RunSummary
from applybench.runner import StoppedError, unjudged
from applybench.tasks.model import TaskRef
from applybench.tasks.suites import MIN_SALT, SUITES, hidden_suite
from tests.test_report import episode, finished


def told(result: Result) -> str:
    """What a person reads. A terminal gets it in colours and in a frame, and so does GitHub."""
    plain = Text.from_ansi(result.output).plain
    return " ".join(plain.replace("\u2502", " ").split())


def test_version_flag_prints_the_package_version() -> None:
    result = CliRunner().invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == f"applybench {__version__}"


@pytest.mark.parametrize("error", ["KeyError: '[/INST]'", "unexpected [/tool_call]", "[red]"])
def test_an_error_that_looks_like_markup_is_printed_as_it_is(
    monkeypatch: pytest.MonkeyPatch, error: str
) -> None:
    ref = TaskRef(family="classic", lang="en", seed=1)
    judged = unjudged(ref, "x")

    async def failing_run(*args: object, **more: object) -> RunSummary:
        on_result = args[5]
        assert callable(on_result)
        on_result(
            EpisodeResult(
                agent="a", task_id=ref.id, attempt=1, seconds=1, error=error, load_average=0.5,
                started_at=judged.started_at, ended_at=judged.started_at,
                verdict=judged.verdict, events=judged.events,
            )
        )  # fmt: skip
        return finished()

    monkeypatch.setattr(cli, "run_suite", failing_run)
    result = CliRunner().invoke(app, ["run", "--agents", "noop"])

    assert result.exit_code == 0, result.exception
    assert error in told(result)


@pytest.mark.parametrize("command", ["run", "check"])
def test_an_unknown_suite_is_a_usage_error(command: str) -> None:
    result = CliRunner().invoke(app, [command, "--suite", "nope"])

    assert result.exit_code == 2
    assert "unknown suite 'nope'" in told(result)


@pytest.mark.parametrize("command", ["run", "check"])
@pytest.mark.parametrize("salt", [None, "too short"])
def test_the_hidden_suite_needs_a_salt_nobody_can_guess(
    tmp_path: Path, command: str, salt: str | None
) -> None:
    given = []
    if salt:
        (tmp_path / "salt").write_text(salt)
        given = ["--salt-file", str(tmp_path / "salt")]

    result = CliRunner().invoke(app, [command, "--suite", "hidden", *given])

    assert result.exit_code == 2
    assert ("can be guessed" if salt else "--salt-file") in told(result)
    assert salt is None or salt not in told(result)


def test_a_run_on_the_hidden_suite_carries_the_hash_of_its_salt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    salt = "s" * MIN_SALT
    (tmp_path / "salt").write_text(f"{salt}\n")
    calls: list[tuple[object, ...]] = []

    async def noted_run(*args: object, **more: object) -> RunSummary:
        calls.append(args)
        return finished()

    monkeypatch.setattr(cli, "run_suite", noted_run)
    monkeypatch.setenv("APPLYBENCH_SALT_FILE", str(tmp_path / "salt"))
    result = CliRunner().invoke(app, ["run", "--suite", "hidden", "--agents", "noop"])

    suite = hidden_suite(salt)
    assert result.exit_code == 0, result.exception
    assert calls[0][:2] == ("hidden", suite.refs)
    assert calls[0][-1] == suite.salt_sha256
    assert "not the published one" in told(result)
    assert salt not in told(result)


def test_a_run_can_be_limited_to_some_tasks(monkeypatch: pytest.MonkeyPatch) -> None:
    picked: list[object] = []

    async def noted_run(*args: object, **more: object) -> RunSummary:
        picked.append(more["only"])
        return finished()

    monkeypatch.setattr(cli, "run_suite", noted_run)
    noop = ["run", "--suite", "smoke", "--agents", "noop", "--only"]
    some = CliRunner().invoke(app, [*noop, "traps-pl-3, classic-en-1"])
    other = CliRunner().invoke(app, [*noop, "traps-pl-101"])

    assert some.exit_code == 0, some.exception
    assert picked == [["traps-pl-3", "classic-en-1"]]
    assert other.exit_code == 2
    assert "unknown task(s) in smoke: traps-pl-101" in told(other)


def test_check_can_look_at_some_kinds_of_form_only(monkeypatch: pytest.MonkeyPatch) -> None:
    looked: list[TaskRef] = []

    async def noted_run(*args: object, **more: object) -> RunSummary:
        refs = args[1]
        assert isinstance(refs, list)
        looked.extend(refs)
        return finished()

    monkeypatch.setattr(cli, "run_suite", noted_run)
    check = ["check", "--suite", "smoke", "--families"]
    some = CliRunner().invoke(app, [*check, "traps, wizard"])
    none = CliRunner().invoke(app, [*check, "wizzard"])

    assert some.exit_code == 0, some.exception
    assert looked == [ref for ref in SUITES["smoke"] if ref.family in ("traps", "wizard")]
    assert f"{len(looked)} of {len(looked)} tasks of smoke are solvable" in told(some)
    assert none.exit_code == 2
    assert "unknown kind(s) of form: wizzard" in told(none)


@pytest.mark.parametrize("unsolved", [0, 1])
def test_check_fails_and_names_the_task_that_cannot_be_solved(
    monkeypatch: pytest.MonkeyPatch, unsolved: int
) -> None:
    refs = SUITES["smoke"]

    async def solving_run(*args: object, **more: object) -> RunSummary:
        on_result = args[5]
        assert callable(on_result)
        for number, ref in enumerate(refs):
            on_result(episode(ref.id, accuracy=0.5 if number < unsolved else 1.0))
        return finished()

    monkeypatch.setattr(cli, "run_suite", solving_run)
    result = CliRunner().invoke(app, ["check", "--suite", "smoke"])

    assert result.exit_code == unsolved
    assert f"{len(refs) - unsolved} of {len(refs)} tasks of smoke are solvable" in told(result)
    assert (refs[0].id in told(result)) == bool(unsolved)


LOCAL = "ollama/qwen3.5:2b+reasoning_effort=none"
PAID = "anthropic/claude-haiku-5-5"


def test_every_agent_that_needs_a_model_meets_every_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[tuple[object, Access]] = []

    async def noted_run(*args: object, **more: object) -> RunSummary:
        access = more["access"]
        assert isinstance(access, Access)
        seen.append((args[2], access))
        return finished()

    monkeypatch.setattr(cli, "run_suite", noted_run)
    command = ["run", "--agents", "noop,loop", "--model", f"{LOCAL}, ollama/x", "--max-calls", "9"]
    live = CliRunner().invoke(app, command)
    recorded = CliRunner().invoke(app, [*command, "--recording", str(tmp_path)])
    replayed = CliRunner().invoke(app, [*command, "--recording", str(tmp_path), "--replay"])

    assert [result.exit_code for result in (live, recorded, replayed)] == [0, 0, 0]
    agents, access = seen[0]
    assert isinstance(agents, dict)
    assert list(agents) == ["noop", f"loop@{LOCAL}", "loop@ollama/x"]
    assert {name: str(ref) for name, ref in access.models.items()} == {
        f"loop@{LOCAL}": LOCAL,
        "loop@ollama/x": "ollama/x",
    }
    assert access.calls_per_run == 9
    assert [access.mode for _, access in seen] == [Mode.LIVE, Mode.RECORD, Mode.REPLAY]


@pytest.mark.parametrize(
    ("options", "complaint"),
    [
        (["--agents", "loop"], "loop needs --model"),
        (["--agents", "noop", "--model", LOCAL], "--model is for: loop"),
        (["--agents", "loop", "--model", "nobody/x"], "is not provider/model"),
        (["--agents", "loop", "--model", LOCAL, "--replay"], "--replay needs --recording"),
        (["--agents", "loop", "--model", LOCAL, "--max-usd", "lots"], "is not an amount"),
        (["--agents", "loop", "--model", LOCAL, "--max-usd", "NaN"], "is not an amount"),
        (["--agents", "loop", "--model", PAID], "costs money"),
        (["--agents", "loop", "--model", PAID, "--allow-paid"], "costs money"),
        (["--agents", "loop", "--model", PAID, "--max-usd", "5"], "costs money"),
        (["--agents", "loop", "--model", PAID, "--allow-paid", "--max-usd", "5"], "needs a key"),
    ],
)
def test_a_run_with_a_model_that_is_not_thought_through_never_starts(
    monkeypatch: pytest.MonkeyPatch, options: list[str], complaint: str
) -> None:
    async def no_run(*args: object, **more: object) -> RunSummary:
        raise AssertionError("the run started")

    monkeypatch.setattr(cli, "run_suite", no_run)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    result = CliRunner().invoke(app, ["run", *options])

    assert result.exit_code == 2, result.output
    assert complaint in told(result)


@pytest.mark.parametrize(
    ("model", "key", "complaint"),
    [
        (PAID, "  \n", "needs a key in ANTHROPIC_API_KEY"),
        ("anthropic/claude-next", "a key", "no price for anthropic/claude-next"),
    ],
)
def test_a_paid_model_needs_a_key_with_something_in_it_and_a_price(
    monkeypatch: pytest.MonkeyPatch, model: str, key: str, complaint: str
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", key)
    paid = ["--model", model, "--allow-paid", "--max-usd", "5"]
    result = CliRunner().invoke(app, ["run", "--agents", "loop", *paid])

    assert result.exit_code == 2, result.output
    assert complaint in told(result)


def test_a_directory_in_which_another_run_is_at_work_is_refused(tmp_path: Path) -> None:
    with Bundle(tmp_path).alone():
        result = CliRunner().invoke(app, ["run", "--agents", "noop", "--out", str(tmp_path)])

    assert result.exit_code == 2, result.output
    assert "another run is at work" in told(result)


def test_a_program_finds_no_answers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Neither those of this code nor those of earlier runs, and not the salt of hidden forms."""
    seen: list[Program] = []

    async def noted_run(*args: object, **more: object) -> RunSummary:
        agents = args[2]
        assert isinstance(agents, dict)
        seen.extend(agents.values())
        return finished()

    monkeypatch.setattr(cli, "run_suite", noted_run)
    monkeypatch.setattr(cli, "obstacle", lambda: "")
    out, recording, salt = tmp_path / "second", tmp_path / "answers", tmp_path / "salt"
    salt.write_text("s" * MIN_SALT)
    (tmp_path / "first").mkdir()
    (tmp_path / "first" / "plan.json").write_text("{}")
    places = ["--out", str(out), "--recording", str(recording), "--salt-file", str(salt)]
    model = ["--model", LOCAL, "--suite", "hidden"]
    result = CliRunner().invoke(app, ["run", "--program", "mine=true", *model, *places])

    assert result.exit_code == 0, result.output
    assert {*copies(), out, tmp_path / "first", recording, salt} == {*seen[0].hidden}
    # A folder that comes into being later could not be hidden.
    assert recording.is_dir()


def test_every_copy_of_the_code_that_git_knows_holds_answers(tmp_path: Path) -> None:
    main, other = tmp_path / "main", tmp_path / "other"
    package = main / "src" / "applybench"
    package.mkdir(parents=True)
    assert copies(package) == [package]

    (main / "pyproject.toml").touch()
    assert copies(package) == [main]
    who = ("-c", "user.name=a", "-c", "user.email=a@example.org", "-c", "commit.gpgsign=false")
    for words in (["init"], ["add", "."], ["commit", "-m", "x"], ["worktree", "add", str(other)]):
        command = ["git", "-C", str(main), *who, *words]
        subprocess.run(command, check=True, capture_output=True)  # noqa: S603
    known = {main, other, main / ".git"}
    assert {*copies(package)} == known
    (other / "src" / "applybench").mkdir(parents=True)
    assert {*copies(other / "src" / "applybench")} == known


def test_a_replay_of_a_paid_model_needs_neither_a_key_nor_a_budget(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async def noted_run(*args: object, **more: object) -> RunSummary:
        return finished()

    monkeypatch.setattr(cli, "run_suite", noted_run)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    replay = ["--model", PAID, "--recording", str(tmp_path), "--replay"]
    result = CliRunner().invoke(app, ["run", "--agents", "loop", *replay])

    assert result.exit_code == 0, result.output


def test_a_suite_that_stopped_says_how_to_go_on(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async def stopping_run(*args: object, **more: object) -> RunSummary:
        raise StoppedError("600 s have passed", 7, 26)

    monkeypatch.setattr(cli, "run_suite", stopping_run)
    command = ["run", "--agents", "loop", "--model", LOCAL, "--stop-after", "600"]
    result = CliRunner().invoke(app, [*command, "--recording", str(tmp_path)])

    assert result.exit_code == 3
    assert "Stopped after 7 of 26 runs: 600 s have passed" in told(result)
    assert "The same command with --resume goes on from here" in told(result)
