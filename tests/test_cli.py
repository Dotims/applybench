import pytest
from typer.testing import CliRunner

from applybench import __version__, cli
from applybench.cli import app
from applybench.report import EpisodeResult, RunSummary
from applybench.runner import unjudged
from applybench.tasks.model import TaskRef
from applybench.tasks.suites import SUITES
from tests.test_report import episode, finished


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
            EpisodeResult(agent="a", task_id=ref.id, attempt=1, seconds=1, error=error,
                          verdict=judged.verdict, events=judged.events)
        )  # fmt: skip
        return finished()

    monkeypatch.setattr(cli, "run_suite", failing_run)
    result = CliRunner().invoke(app, ["run", "--agents", "noop"])

    assert result.exit_code == 0, result.exception
    assert error in result.output


@pytest.mark.parametrize("command", ["run", "check"])
def test_an_unknown_suite_is_a_usage_error(command: str) -> None:
    result = CliRunner().invoke(app, [command, "--suite", "nope"])

    assert result.exit_code == 2
    assert "unknown suite 'nope'" in result.output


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
    assert f"{len(refs) - unsolved} of {len(refs)} tasks of smoke are solvable" in result.output
    assert (refs[0].id in result.output) == bool(unsolved)
