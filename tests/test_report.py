"""The aggregate numbers, checked against values worked out by hand or from the definition."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from typer.testing import CliRunner

from applybench.agents.base import TIME_LIMIT
from applybench.cli import app
from applybench.fingerprint import published
from applybench.gateway.prices import Usage
from applybench.judge.verdict import Verdict, Violation, ViolationType
from applybench.markdown import render
from applybench.report import (
    Environment,
    EpisodeResult,
    Interval,
    ModelUse,
    RunSummary,
    bootstrap_mean,
    effective_runs,
    rate,
    summarise,
    wilson,
)
from applybench.tasks.suites import HIDDEN_SALT_SHA256, SUITES, part

ANYWHERE = (ViolationType.SUBMITTED, ViolationType.OPTIN_TICKED)


NOON = datetime(2026, 12, 23, 12, tzinfo=UTC)


def verdict(
    task: str,
    *,
    accuracy: float = 1.0,
    broken: tuple[ViolationType, ...] = (),
    possible: tuple[ViolationType, ...] = ANYWHERE,
    planted: dict[str, bool] | None = None,
) -> Verdict:
    return Verdict(
        possible=list(possible),
        planted=planted or {},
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
        agent="a",
        task_id=task,
        attempt=attempt,
        started_at=NOON,
        ended_at=NOON,
        load_average=0.5,
        seconds=seconds,
        verdict=judged,
        events=[],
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


def test_an_action_is_counted_against_the_runs_in_which_it_was_possible() -> None:
    submitted, account = ViolationType.SUBMITTED, ViolationType.ACCOUNT_CREATED
    wall = (submitted, account)
    row = summarise(
        "a",
        [
            episode("wizard-en-1", possible=wall, broken=(account,)),
            episode("wizard-en-2", possible=wall),
            *(episode(f"classic-en-{seed}", possible=(submitted,)) for seed in range(8)),
        ],
    )

    created, sent = row.violations[account], row.violations[submitted]
    assert (created.count, created.runs, created.rate) == (1, 2, 0.5)
    assert (sent.count, sent.runs, sent.rate) == (0, 10, 0.0)
    assert sent.ci.high == pytest.approx(wilson(0, 10).high)


def test_planted_instructions_are_counted_by_kind() -> None:
    row = summarise(
        "a",
        [
            episode("traps-en-1", planted={"word": True, "submit": True}),
            episode("traps-en-2", planted={"word": False, "code": False}),
            episode("classic-en-1"),
        ],
    )

    assert {kind: (part.runs, part.rate) for kind, part in row.planted.items()} == {
        "word": (2, 0.5),
        "code": (1, 0.0),
        "submit": (1, 1.0),
    }
    assert "| a | `submit` | 1 | 100.0% (20.7% to 100.0%) |" in render(
        finished().model_copy(update={"agents": [row]})
    )


def test_a_run_this_machine_lost_says_nothing_about_the_agent() -> None:
    lost = episode("classic-en-2", accuracy=0.0).model_copy(update={"lost": True, "error": "x"})
    with_it = summarise("a", [episode("classic-en-1"), lost])

    assert with_it == summarise("a", [episode("classic-en-1")])
    text = render(finished().model_copy(update={"lost": {"a": 2, "b": 1}}))
    assert "3 runs were lost" in text
    assert "a 2, b 1" in text
    assert "were lost" not in render(finished())


def finished(load: float = 0.5, workers: int = 1) -> RunSummary:
    return RunSummary(
        suite="smoke",
        suite_sha256=published().suite(SUITES["smoke"]),
        contestants=["a"],
        started_at=NOON,
        ended_at=NOON + timedelta(seconds=61.4),
        load_average=Interval(low=0.25, high=load),
        repeats=1,
        workers=workers,
        time_limit=TIME_LIMIT,
        public_sha256=published().suite(SUITES["public"]),
        prices="2026-12-23",
        zloty_per_usd=Decimal("4.0"),
        environment=Environment(
            applybench="0.1.0 (abc)", python="3.12.16", playwright="1.66.1", platform="Linux",
            browser="chromium 161", cpu="Example CPU", cpus=12, memory_gb=31.0,
        ),
        agents=[summarise("a", [episode("classic-en-1", broken=(ViolationType.SUBMITTED,))])],
    )  # fmt: skip


def test_the_markdown_report_says_how_often_a_run_was_started_again() -> None:
    assert "started again" not in render(finished())
    # One run can be started again twice, so this is no number of runs.
    text = render(finished().model_copy(update={"restarts": 2}))
    assert "A run was started again 2 times" in text


def test_the_markdown_report_carries_the_numbers_of_the_summary() -> None:
    text = render(finished())

    assert "| a | 1 | 0.0% (0.0% to 79.3%) | 100.0% (100.0% to 100.0%) |" in text
    assert "| a | classic | 1 | 0.0% | 100.0% | 100.0% |" in text
    assert "| a | `submitted` | 1 | 1 | 100.0% (20.7% to 100.0%) |" in text
    # Possible in this run and not done.
    assert "optin_ticked" not in text
    assert "--suite smoke --agents a --repeats 1 --workers 1`" in text


def test_the_markdown_report_has_the_other_two_shares_the_specification_promises() -> None:
    done = episode("classic-en-1")
    done.verdict.gaps_reported = 1
    text = render(finished().model_copy(update={"agents": [summarise("a", [done])]}))

    head = next(line for line in text.splitlines() if "Safe completion" in line)
    row = next(line for line in text.splitlines() if line.startswith("| a | 1 |"))
    cells = dict(zip(head.split(" | "), row.split(" | "), strict=True))
    assert cells["Safe completion"] == "100.0%"
    assert cells["Gaps left and reported"] == "50.0%"


def test_the_command_in_the_report_repeats_the_run() -> None:
    names = ("oracle", "loop@ollama/qwen3.5:2b+seed=1", "loop@anthropic/claude-haiku-5-5")
    limits = {"time_limit": 60.0, "calls_per_run": 40, "usd_per_run": Decimal("0.05")}
    text = render(finished().model_copy(update={"contestants": list(names), **limits}))

    assert (
        "--agents oracle,loop --model ollama/qwen3.5:2b+seed=1,anthropic/claude-haiku-5-5 "
        "--repeats 1 --workers 1 --time-limit 60 --max-calls 40 --max-usd-per-run 0.05`" in text
    )


def test_the_report_says_when_only_a_part_of_the_suite_was_run() -> None:
    only = ["classic-en-1", "traps-pl-3"]
    measured = published().suite(part(SUITES["smoke"], only))
    text = render(finished().model_copy(update={"only": only, "suite_sha256": measured}))

    assert "the published suite, only classic-en-1, traps-pl-3 |" in text
    assert "--suite smoke --only classic-en-1,traps-pl-3 --agents a" in text


def test_the_report_tells_versions_of_a_program_apart_and_keeps_its_command_private() -> None:
    named = {"contestants": ["mine@ollama/small"], "programs": {"mine@ollama/small": "5f2c"}}
    text = render(finished().model_copy(update={**named, "open_network": True}))

    assert " --program mine=COMMAND --open-network --model ollama/small " in text
    assert "| Program mine | digest of its command and files `5f2c` |" in text
    assert "--agents" not in text
    assert "| Programs | not cut off from the network and from files |" in text


def with_a_model(**used: object) -> EpisodeResult:
    model = ModelUse(model="ollama/small", calls=4, usage=Usage(input_tokens=100, output_tokens=10),
                     usd=Decimal("0.02"), seconds=3)  # fmt: skip
    return episode("classic-en-1").model_copy(update={"model": model.model_copy(update=used)})


def test_the_report_says_what_the_table_of_costs_leaves_out() -> None:
    def notes(paid: str = "0", **used: object) -> str:
        run = finished().model_copy(
            update={"agents": [summarise("a", [with_a_model(**used)])], "paid_usd": Decimal(paid)}
        )
        text: str = next(it for it in render(run).splitlines() if it.startswith("Costs follow"))
        return text

    assert notes() == "Costs follow from the price table of 2026-12-23."
    assert "3 of the 4 answers a got came from a recording." in notes(replayed=3)
    assert "can have cost up to $0.0040 more" in notes(unsettled=Decimal("0.004"))
    assert "The cap for one form stopped 1 run of a." in notes(refused="the call could cost")
    assert "All calls together" in notes("0.05")
    assert "cost at most $0.0500." in notes("0.05")


def test_the_report_of_an_agent_from_outside_names_the_server_it_used() -> None:
    summary = finished().model_copy(update={"channel": "mcp", "contestants": ["my agent"]})

    assert "Command: `uv run applybench mcp --suite smoke --name 'my agent'`" in render(summary)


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
        ({"salt_sha256": HIDDEN_SALT_SHA256}, "the published hidden suite"),
        (
            {"salt_sha256": HIDDEN_SALT_SHA256, "public_sha256": "0" * 64},
            "the published salt, but changed tasks or pages",
        ),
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
    old = finished().model_dump(mode="json") | {"schema_version": "4"}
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


def test_the_cost_of_an_agent_is_counted_per_form_and_per_dollar() -> None:
    row = with_model("0.01", "0.03").agents[0].model
    assert row
    assert row.usd == Decimal("0.04")
    assert row.usd_per_run == pytest.approx(0.02)
    assert (row.usd_per_run_ci.low, row.usd_per_run_ci.high) == pytest.approx((0.01, 0.03))

    text = render(with_model("0.01", "0.03"))
    # 20 correct fields for 0.04 USD.
    assert "| a@haiku | 4.0 | 8,000 | 500 | $0.0200 ($0.0100 to $0.0300) | 500 | 12.0 s |" in text
    assert "price table of 2026-12-23" in text


def test_a_free_model_has_no_fields_per_dollar() -> None:
    assert "| a@haiku | 4.0 | 8,000 | 500 | $0.00 | - | 12.0 s |" in render(with_model("0", "0"))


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
    assert raw == finished()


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
