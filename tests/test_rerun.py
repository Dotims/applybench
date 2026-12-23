"""Whether somebody who repeats a run gets the published result."""

from pathlib import Path

from typer.testing import CliRunner

from applybench.cli import app
from applybench.rerun import compare
from tests.test_export import made, named


def said(first: Path, second: Path) -> tuple[int, str]:
    result = CliRunner().invoke(app, ["compare", str(first), str(second)])
    return result.exit_code, " ".join(result.output.split())


def test_the_speed_of_a_machine_changes_no_result() -> None:
    mine, published = named("a"), named("a").model_copy(deep=True)
    published.verdict.events += 7
    published.seconds *= 3

    assert compare([mine], [published]) == (1, [], (0, 0))


def test_a_run_that_is_repeated_comes_out_the_same(tmp_path: Path) -> None:
    published = made(tmp_path / "published", named("a"), named("b"))
    mine = made(tmp_path / "mine", named("a"))

    code, text = said(published, mine)

    assert code == 0
    assert text.startswith(f"1 of 1 forms ended the same way. 1 more are only in {published}")


def test_every_form_that_ended_differently_is_named(tmp_path: Path) -> None:
    published = made(tmp_path / "published", named("a", accuracy=0.8), named("b"))
    mine = made(tmp_path / "mine", named("a", accuracy=0.5), named("b"))

    code, text = said(published, mine)

    assert code == 1
    assert "1 of 2 forms ended the same way." in text
    assert text.count("classic-en-1") == 2


def test_two_runs_without_a_common_form_prove_nothing(tmp_path: Path) -> None:
    code, text = said(made(tmp_path / "one", named("a")), made(tmp_path / "two", named("b")))

    assert code == 1
    assert "0 of 0 forms" in text
