"""The README holds the numbers of the runs in `results/`."""

from pathlib import Path

import pytest

from applybench.readme import END, START, finished, table, updated

ROOT = Path(__file__).parents[1]


def test_the_readme_has_the_numbers_of_the_results() -> None:
    text = (ROOT / "README.md").read_text()
    assert updated(text, finished(ROOT / "results")) == text, "run `make results`"


def test_a_part_of_a_suite_is_in_no_table(tmp_path: Path) -> None:
    (whole, *_) = finished(ROOT / "results")
    for name, only in (("whole", []), ("part", ["classic-en-1"])):
        (tmp_path / name).mkdir()
        run = whole.model_copy(update={"only": only})
        (tmp_path / name / "summary.json").write_text(run.model_dump_json())
    assert finished(tmp_path) == [whole]


def test_a_later_run_of_an_agent_replaces_the_earlier_one() -> None:
    (run, *_) = finished(ROOT / "results")
    (agent, *others) = run.agents
    better = agent.model_copy(update={"ready_rate": 1.0, "accuracy": 0.5})
    again = run.model_copy(update={"agents": [better]})
    lines = [
        line for line in table([run, again]).splitlines() if line.startswith(f"| {agent.agent} |")
    ]
    assert len(lines) == 1
    assert f"{agent.runs} of {agent.runs} | 50.0%" in lines[0]
    assert len(others) + 3 == len(
        [it for it in table([run, again]).splitlines() if it.startswith("|")]
    )


@pytest.mark.parametrize("before", ["", "old numbers\n"])
def test_only_the_part_between_the_marks_changes(before: str) -> None:
    runs = finished(ROOT / "results")
    text = updated(f"above\n{START}\n{before}{END}\nbelow\n", runs)
    assert text.startswith(f"above\n{START}\n")
    assert text.endswith(f"{END}\nbelow\n")
    assert "old numbers" not in text
    assert updated(text, runs) == text
