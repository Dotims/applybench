import pytest
from typer.testing import CliRunner

from applybench import __version__, cli
from applybench.cli import app
from applybench.report import EpisodeResult, RunSummary
from applybench.runner import unjudged
from applybench.tasks.model import TaskRef
from tests.test_report import finished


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
