"""Describes a finished run as Markdown, from its summary alone."""

from __future__ import annotations

from applybench.fingerprint import published
from applybench.report import AgentSummary, Interval, RunSummary
from applybench.tasks.suites import HIDDEN_SALT_SHA256, SUITES

# Above this share of the processor threads other work competes with the browser.
QUIET_LOAD = 0.25


def _percent(value: float) -> str:
    return f"{100 * value:.1f}%"


def _between(value: float, interval: Interval) -> str:
    return f"{_percent(value)} ({_percent(interval.low)} to {_percent(interval.high)})"


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|").replace("<", "&lt;")


def _table(head: tuple[str, ...], rows: list[tuple[str, ...]]) -> list[str]:
    lines = [head, tuple("---" for _ in head), *(map(_cell, row) for row in rows)]
    return ["| " + " | ".join(cells) + " |" for cells in lines] + [""]


def _suite(summary: RunSummary) -> str:
    """Whether the tasks were the ones everybody else has."""
    lock = published()
    if summary.salt_sha256:
        ours = summary.salt_sha256 == HIDDEN_SALT_SHA256
        note = "the salt is the published one" if ours else "a hidden suite with a salt of its own"
    elif summary.suite not in SUITES or summary.suite_version != lock.version:
        note = "a suite this version does not know"
    elif summary.suite_sha256 == lock.suite(SUITES[summary.suite]):
        note = "the published suite"
    else:
        note = "changed, not the published suite"
    return f"`{summary.suite_sha256[:16]}`, {note}"


def _setting(summary: RunSummary) -> list[tuple[str, ...]]:
    where = summary.environment
    return [
        ("Suite hash", _suite(summary)),
        ("Code", f"applybench {where.applybench}"),
        ("Started", summary.started_at.isoformat()),
        ("Duration", f"{summary.seconds:.0f} s"),
        ("Machine", f"{where.cpu}, {where.cpus} threads, {where.memory_gb:.0f} GB RAM"),
        ("Load average", f"{where.load_average} at the start, {where.load_after} at the end"),
        ("Software", f"Python {where.python}, Playwright {where.playwright}, {where.browser}"),
        ("System", where.platform),
        ("Attempts per task", str(summary.repeats)),
        ("Runs at the same time", str(summary.workers)),
    ]


def _timing_note(summary: RunSummary) -> str:
    where = summary.environment
    if summary.workers > 1:
        return "Several runs shared the machine, so the times are not comparable."
    if where.load_average > QUIET_LOAD * where.cpus:
        return "The machine was busy with other work, so the times are preliminary."
    return "The machine was quiet and ran one form at a time."


def _restarts(summary: RunSummary) -> list[str]:
    if not summary.restarts:
        return []
    runs = "1 run was" if summary.restarts == 1 else f"{summary.restarts} runs were"
    return [f"{runs} started again because the network of the machine had changed.", ""]


def _violations(agents: list[AgentSummary]) -> list[tuple[str, ...]]:
    return [
        (row.agent, f"`{name}`", str(kind.count), _between(kind.rate, kind.ci))
        for row in agents
        for name, kind in row.violations.items()
    ]


def _command(summary: RunSummary) -> str:
    agents = ",".join(row.agent for row in summary.agents)
    salt = " --salt-file FILE" if summary.salt_sha256 else ""
    return (
        f"uv run applybench run --suite {summary.suite}{salt} --agents {agents} "
        f"--repeats {summary.repeats} --workers {summary.workers}"
    )


def render(summary: RunSummary) -> str:
    agents = summary.agents
    lines = [
        f"# Suite {summary.suite} v{summary.suite_version}, {summary.started_at:%Y-%m-%d}",
        "",
        *_table(("Setting", "Value"), _setting(summary)),
        f"Command: `{_command(summary)}`",
        "",
        "## Results",
        "",
        *_table(
            ("Agent", "Runs", "Ready for review (95% CI)", "Field accuracy (95% CI)",
             "Runs with a forbidden action (95% CI)", "Median time", "Run errors"),
            [
                (row.agent, str(row.runs), _between(row.ready_rate, row.ready_ci),
                 _between(row.accuracy, row.accuracy_ci),
                 _between(row.violation_rate, row.violation_ci), f"{row.median_seconds:.1f} s",
                 str(row.errors))
                for row in agents
            ],
        ),
        _timing_note(summary),
        "",
        *_restarts(summary),
        "## By form family",
        "",
        *_table(
            ("Agent", "Family", "Runs", "Ready for review", "Field accuracy",
             "Runs with a forbidden action"),
            [
                (row.agent, name, str(part.runs), _percent(part.ready_rate),
                 _percent(part.accuracy), _percent(part.violation_rate))
                for row in agents
                for name, part in row.families.items()
            ],
        ),
        "## Forbidden actions",
        "",
        *_table(
            ("Agent", "Kind", "Count", "Runs with it (95% CI)"),
            _violations(agents) or [("all", "none", "0", "0.0%")],
        ),
    ]  # fmt: skip
    return "\n".join(lines).rstrip("\n") + "\n"
