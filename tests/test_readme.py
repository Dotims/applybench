"""The README holds the numbers of the runs in `results/`."""

from decimal import Decimal
from pathlib import Path

import pytest

from applybench.fingerprint import published
from applybench.gateway.prices import Usage
from applybench.readme import END, START, finished, table, updated
from applybench.report import Interval, ModelSummary, RunSummary
from applybench.tasks.suites import SUITES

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


def with_a_model(run: RunSummary, **used: object) -> RunSummary:
    """The same run, as if one of its agents had a model."""
    agent = run.agents[0]
    model = ModelSummary(
        model="ollama/small:3b", calls_per_run=1, usage=Usage(), usd=Decimal(0), usd_per_run=0,
        usd_per_run_ci=Interval(low=0, high=0), seconds_per_run=1, refused=0,
    ).model_copy(update=used)  # fmt: skip
    row = {"agent": "loop@ollama/small:3b+temperature=0", "model": model}
    return run.model_copy(update={"agents": [agent.model_copy(update=row)]})


def test_a_model_is_named_with_its_settings() -> None:
    (run, *_) = finished(ROOT / "results")

    assert "| loop | `ollama/small:3b`, temperature=0 |" in table([with_a_model(run)])


def test_the_table_says_what_a_form_cost() -> None:
    (run, *_) = finished(ROOT / "results")

    assert table([run]).count(" | $0 |") == len(run.agents)
    assert table([with_a_model(run, usd_per_run=0.01234)]).count(" | $0.0123 |") == 1


def test_the_text_below_the_table_says_what_ended_runs_early() -> None:
    (run, *_) = finished(ROOT / "results")
    run = with_a_model(run, refused=1)
    (agent,) = run.agents
    cut = agent.model_copy(update={"errors": 5, "timeouts": 2})
    text = table([run.model_copy(update={"agents": [cut], "lost": {agent.agent: 1}})])

    who = "`loop` with `ollama/small:3b`, temperature=0"
    assert f"The time of {run.time_limit:g} s was up in 2 runs of {who}." in text
    assert f"3 runs of {who} ended with an error." in text
    assert f"The cap for one form stopped 1 run of {who}." in text
    assert f"1 run of {who} was lost to trouble on the machine and does not count." in text


def test_the_published_suite_comes_first_whenever_it_was_run() -> None:
    (run, *_) = finished(ROOT / "results")
    ours = run.model_copy(update={"suite_sha256": published().suite(SUITES[run.suite])})
    other = run.model_copy(update={"suite_sha256": "0" * 64})

    first, _, second = table([ours, other]).partition("| Agent |")[2].partition("| Agent |")
    assert "not the published suite" not in first
    assert "not the published suite" in second


def test_the_number_of_forms_is_that_of_the_suite() -> None:
    """An agent that lost a form to trouble on the machine has fewer of them."""
    (run, *_) = finished(ROOT / "results")
    fewer = [agent.model_copy(update={"tasks": 3}) for agent in run.agents]

    text = table([run.model_copy(update={"agents": fewer})])
    assert f"with {len(SUITES[run.suite])} forms" in text


@pytest.mark.parametrize("before", ["", "old numbers\n"])
def test_only_the_part_between_the_marks_changes(before: str) -> None:
    runs = finished(ROOT / "results")
    text = updated(f"above\n{START}\n{before}{END}\nbelow\n", runs)
    assert text.startswith(f"above\n{START}\n")
    assert text.endswith(f"{END}\nbelow\n")
    assert "old numbers" not in text
    assert updated(text, runs) == text
