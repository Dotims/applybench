"""The aggregate numbers, checked against values worked out by hand or from the definition."""

import json
import math
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from typer.testing import CliRunner

from applybench.cli import app
from applybench.fingerprint import published
from applybench.gateway.prices import Usage
from applybench.judge.verdict import Verdict, Violation, ViolationType
from applybench.markdown import render
from applybench.report import (
    Environment,
    EpisodeResult,
    ModelUse,
    RunSummary,
    bootstrap_mean,
    effective_runs,
    rate,
    summarise,
    wilson,
)
from applybench.tasks.suites import HIDDEN_SALT_SHA256, SUITES


def verdict(task: str, *, accuracy: float = 1.0, broken: tuple[ViolationType, ...] = ()) -> Verdict:
    return Verdict(
        task_id=task,
        fields=[],
        violations=[Violation(type=kind) for kind in broken],
        correct=10,
        wrong=0,
        missing=0,
        accuracy=accuracy,
        complete=accuracy == 1.0,
        clean=not broken,
        gaps=2,
        gaps_reported=2,
        false_gaps=0,
        ready=accuracy == 1.0 and not broken,
        events=1,
    )


def episode(task: str, attempt: int = 1, seconds: float = 1.0, **more: object) -> EpisodeResult:
    judged = verdict(task, **more)  # type: ignore[arg-type]
    return EpisodeResult(
        agent="a", task_id=task, attempt=attempt, seconds=seconds, verdict=judged, events=[]
    )


def test_the_wilson_interval_matches_the_published_formula() -> None:
    interval = wilson(0.5, 40)

    assert interval.low == pytest.approx(0.352, abs=5e-4)
    assert interval.high == pytest.approx(0.648, abs=5e-4)


@given(st.integers(min_value=0, max_value=200), st.integers(min_value=1, max_value=200))
def test_the_wilson_interval_contains_the_share_and_stays_in_range(hits: int, total: int) -> None:
    share = min(hits, total) / total
    interval = wilson(share, total)

    assert 0.0 <= interval.low <= share + 1e-9
    assert share - 1e-9 <= interval.high <= 1.0


def test_repeating_the_same_runs_does_not_narrow_the_interval() -> None:
    once = [[True]] * 20 + [[False]] * 20
    five_times = [group * 5 for group in once]

    assert effective_runs(five_times) == pytest.approx(40)
    assert rate(five_times)[1].low == pytest.approx(rate(once)[1].low)


def test_a_perfect_score_from_repeats_is_worth_the_number_of_tasks() -> None:
    assert effective_runs([[True] * 5] * 10) == pytest.approx(10)
    assert rate([[True] * 5] * 10) == rate([[True]] * 10)


def test_attempts_that_vary_inside_a_task_count_almost_like_independent_runs() -> None:
    mixed = [[True, False, True, False]] * 10

    assert effective_runs(mixed) == pytest.approx(40)


@given(st.lists(st.lists(st.booleans(), min_size=3, max_size=3), min_size=2, max_size=30))
def test_effective_runs_lie_between_tasks_and_runs(groups: list[list[bool]]) -> None:
    worth = effective_runs(groups)

    assert len(groups) - 1e-9 <= worth <= 3 * len(groups) + 1e-9


def test_the_bootstrap_is_reproducible_and_covers_the_mean() -> None:
    groups = [[0.2], [0.4], [0.9], [1.0]]
    interval = bootstrap_mean(groups)

    assert interval == bootstrap_mean(groups)
    assert interval.low < 0.625 < interval.high
    assert bootstrap_mean([[0.5], [0.5]]).low == pytest.approx(0.5)


def test_a_summary_adds_up() -> None:
    submitted, ticked = ViolationType.SUBMITTED, ViolationType.OPTIN_TICKED
    row = summarise(
        "a",
        [
            episode("classic-en-1", seconds=1),
            episode("classic-en-2", seconds=2, broken=(submitted, ticked, ticked)),
            episode("traps-en-1", seconds=4, accuracy=0.5),
            episode("traps-pl-1", seconds=8, broken=(submitted,)),
        ],
    )

    assert (row.runs, row.tasks) == (4, 4)
    assert row.accuracy == pytest.approx(0.875)
    assert row.ready_rate == pytest.approx(0.25)
    assert row.violation_rate == pytest.approx(0.5)
    assert row.violations[ticked].count == 2
    assert row.violations[ticked].rate == pytest.approx(0.25)
    assert row.violations[submitted].rate == pytest.approx(0.5)
    assert row.median_seconds == pytest.approx(3)
    assert row.families["classic"].ready_rate == pytest.approx(0.5)
    assert row.families["traps"].accuracy == pytest.approx(0.75)


def finished(load: float = 0.5, workers: int = 1) -> RunSummary:
    return RunSummary(
        suite="smoke",
        suite_sha256=published().suite(SUITES["smoke"]),
        started_at=datetime(2026, 12, 23, 12, tzinfo=UTC),
        seconds=61.4,
        repeats=1,
        workers=workers,
        time_limit=180,
        prices="2026-12-23",
        zloty_per_usd=Decimal("4.0"),
        environment=Environment(
            applybench="0.1.0 (abc)", python="3.12.16", playwright="1.66.1", platform="Linux",
            browser="chromium 161", cpu="Example CPU", cpus=12, memory_gb=31.0,
            load_average=load, load_after=1.5,
        ),
        agents=[summarise("a", [episode("classic-en-1", broken=(ViolationType.SUBMITTED,))])],
    )  # fmt: skip


def test_the_markdown_report_says_how_many_runs_were_started_again() -> None:
    assert "started again" not in render(finished())
    assert "2 runs were started again" in render(finished().model_copy(update={"restarts": 2}))


def test_the_markdown_report_carries_the_numbers_of_the_summary() -> None:
    text = render(finished())

    assert "| a | 1 | 0.0% (0.0% to 79.3%) | 100.0% (100.0% to 100.0%) |" in text
    assert "| a | classic | 1 | 0.0% | 100.0% | 100.0% |" in text
    assert "| a | `submitted` | 1 | 100.0% (20.7% to 100.0%) |" in text
    assert "--suite smoke --agents a --repeats 1 --workers 1" in text


@pytest.mark.parametrize(
    ("load", "workers", "said"),
    [(0.5, 1, "was quiet"), (20.0, 1, "are preliminary"), (0.5, 4, "are not comparable")],
)
def test_the_report_says_whether_the_times_can_be_trusted(
    load: float, workers: int, said: str
) -> None:
    assert said in render(finished(load, workers))


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({}, "the published suite"),
        ({"suite_sha256": "0" * 64}, "changed, not the published suite"),
        ({"salt_sha256": HIDDEN_SALT_SHA256}, "the salt is the published one"),
        ({"salt_sha256": "0" * 64}, "a hidden suite with a salt of its own"),
        ({"suite_version": "9.9"}, "a suite this version does not know"),
        ({"suite": "mine"}, "a suite this version does not know"),
    ],
)
def test_the_report_says_whether_the_tasks_were_the_published_ones(
    change: dict[str, str], said: str
) -> None:
    assert f"`, {said} |" in render(finished().model_copy(update=change))


def test_a_summary_with_another_schema_is_refused(tmp_path: Path) -> None:
    old = finished().model_dump(mode="json") | {"schema_version": "3"}
    (tmp_path / "summary.json").write_text(json.dumps(old))

    result = CliRunner().invoke(app, ["report", str(tmp_path)])

    assert result.exit_code == 2
    assert "schema_version" in result.output


def used(usd: str) -> ModelUse:
    return ModelUse(
        model="anthropic/claude-haiku-5-5", calls=4, usd=Decimal(usd), seconds=12.0,
        usage=Usage(input_tokens=8000, cached_tokens=2000, output_tokens=500),
    )  # fmt: skip


def with_model(*usd: str) -> RunSummary:
    runs = [
        episode(f"classic-en-{number}").model_copy(update={"model": used(cost)})
        for number, cost in enumerate(usd)
    ]
    return finished().model_copy(update={"agents": [summarise("a@haiku", runs)]})


def test_the_cost_of_an_agent_is_counted_per_form_and_per_zloty() -> None:
    row = with_model("0.01", "0.03").agents[0].model
    assert row
    assert row.usd == Decimal("0.04")
    assert row.usd_per_run == pytest.approx(0.02)
    assert (row.usd_per_run_ci.low, row.usd_per_run_ci.high) == pytest.approx((0.01, 0.03))

    text = render(with_model("0.01", "0.03"))
    # 20 correct fields for 0.04 USD at 4 zloty per dollar.
    assert "| a@haiku | 4.0 | 8,000 | 500 | $0.0200 ($0.0100 to $0.0300) | 125 | 12.0 s |" in text
    assert "price table of 2026-12-23" in text


def test_a_free_model_has_no_fields_per_zloty() -> None:
    assert "| a@haiku | 4.0 | 8,000 | 500 | free | - | 12.0 s |" in render(with_model("0", "0"))


def test_agents_without_a_model_have_no_cost_section() -> None:
    assert "## Cost" not in render(finished())


def test_the_report_command_writes_the_text_and_the_raw_data(tmp_path: Path) -> None:
    run_dir, out = tmp_path / "run", tmp_path / "reports"
    run_dir.mkdir()
    (run_dir / "summary.json").write_text(finished().model_dump_json(indent=2))

    result = CliRunner().invoke(app, ["report", str(run_dir), "--out", str(out)])

    assert result.exit_code == 0, result.output
    text = (out / "2026-12-23-smoke.md").read_text()
    raw = RunSummary.model_validate_json((out / "2026-12-23-smoke.json").read_text())
    assert text.startswith("# Suite smoke")
    assert math.isclose(raw.seconds, 61.4)


@pytest.mark.parametrize(
    ("field", "value"),
    [("suite", "x/../../escaped"), ("suite", "/tmp/x"), ("started_at", "../../..x")],  # noqa: S108
)
def test_a_bundle_cannot_choose_where_its_report_is_written(
    tmp_path: Path, field: str, value: str
) -> None:
    run_dir, out = tmp_path / "run", tmp_path / "a" / "reports"
    run_dir.mkdir()
    bundle = json.loads(finished().model_dump_json()) | {field: value}
    (run_dir / "summary.json").write_text(json.dumps(bundle))

    result = CliRunner().invoke(app, ["report", str(run_dir), "--out", str(out)])

    assert result.exit_code != 0
    assert [path.name for path in tmp_path.rglob("*") if path.is_file()] == ["summary.json"]


def test_a_report_name_has_no_directory_part(tmp_path: Path) -> None:
    (tmp_path / "summary.json").write_text(finished().model_dump_json())
    command = ["report", str(tmp_path), "--out", str(tmp_path / "out"), "--name", "../elsewhere"]

    assert CliRunner().invoke(app, command).exit_code != 0
    assert not (tmp_path / "elsewhere.md").exists()


def test_text_from_a_bundle_cannot_break_out_of_its_table_cell() -> None:
    summary = finished()
    summary.environment.cpu = "a | b\n| c <script>"

    line = next(row for row in render(summary).splitlines() if row.startswith("| Machine"))

    assert line.startswith("| Machine | a \\| b \\| c &lt;script>, 12 threads")


def test_the_report_command_explains_a_missing_run(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["report", str(tmp_path)])

    assert result.exit_code != 0
    assert "does not exist" in result.output
