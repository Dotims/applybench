"""Describes a finished run as Markdown, from its summary alone."""

from __future__ import annotations

import shlex

from applybench.agents.base import TIME_LIMIT
from applybench.fingerprint import published
from applybench.report import AgentSummary, Interval, RunSummary
from applybench.tasks.suites import HIDDEN, HIDDEN_SALT_SHA256, SUITES, part


def _percent(value: float) -> str:
    return f"{100 * value:.1f}%"


def _between(value: float, interval: Interval) -> str:
    return f"{_percent(value)} ({_percent(interval.low)} to {_percent(interval.high)})"


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|").replace("<", "&lt;")


def _table(head: tuple[str, ...], rows: list[tuple[str, ...]]) -> list[str]:
    lines = [head, tuple("---" for _ in head), *(map(_cell, row) for row in rows)]
    return ["| " + " | ".join(cells) + " |" for cells in lines] + [""]


def standing(summary: RunSummary) -> tuple[bool, str]:
    """Whether the tasks were the ones everybody else has, and in words what they were."""
    lock = published()
    if summary.suite not in (*SUITES, HIDDEN) or summary.suite_version != lock.version:
        return False, "a suite this version does not know"
    if summary.salt_sha256:
        if summary.salt_sha256 != HIDDEN_SALT_SHA256:
            return False, "a hidden suite with a salt of its own"
        if summary.public_sha256 == lock.suite(SUITES["public"]):
            return True, "the published hidden suite"
        return False, "the published salt, but changed tasks or pages"
    if summary.suite_sha256 == lock.suite(part(SUITES[summary.suite], summary.only)):
        return True, "the published suite"
    return False, "changed, not the published suite"


def _suite(summary: RunSummary) -> str:
    _, note = standing(summary)
    picked = f", only {', '.join(summary.only)}" if summary.only else ""
    return f"`{summary.suite_sha256[:16]}`, {note}{picked}"


def _setting(summary: RunSummary) -> list[tuple[str, ...]]:
    where = summary.environment
    programs = {name.partition("@")[0]: digest for name, digest in summary.programs.items()}
    return [
        ("Suite hash", _suite(summary)),
        ("Code", f"applybench {where.applybench}"),
        ("First form", summary.started_at.isoformat(timespec="seconds")),
        ("Last form", summary.ended_at.isoformat(timespec="seconds")),
        ("Machine", f"{where.cpu}, {where.cpus} threads, {where.memory_gb:.0f} GB RAM"),
        ("Load average", f"{summary.load_average.low:.1f} to {summary.load_average.high:.1f}"),
        ("Software", f"Python {where.python}, Playwright {where.playwright}, {where.browser}"),
        ("System", where.platform),
        ("Attempts per task", str(summary.repeats)),
        ("Time limit per form", f"{summary.time_limit:g} s"),
        ("Runs at the same time", str(summary.workers)),
        *[
            (f"Program {name}", f"digest of its command and files `{digest}`")
            for name, digest in programs.items()
        ],
        *([("Programs", "not cut off from the network and from files")] * summary.open_network),
        *([("Pictures", "taken at every step, which adds to the times")] * summary.filmed),
    ]


def _timing_note(summary: RunSummary) -> str:
    if summary.workers > 1:
        return "Several runs shared the machine, so the times are not comparable."
    if not summary.quiet:
        return "The machine was busy with other work, so the times are preliminary."
    return "The machine was quiet and ran one form at a time."


def _trouble(summary: RunSummary) -> list[str]:
    """What this machine did to the runs."""
    said: list[str] = []
    if summary.restarts:
        times = "once" if summary.restarts == 1 else f"{summary.restarts} times"
        said.append(
            f"A run was started again {times}, because the machine had dropped a page or could "
            "not begin."
        )
    if summary.lost:
        lost = sum(summary.lost.values())
        runs = "1 run was" if lost == 1 else f"{lost} runs were"
        whose = ", ".join(f"{_cell(agent)} {count}" for agent, count in summary.lost.items())
        said.append(f"{runs} lost to such trouble and count in no number ({whose}).")
    return [" ".join(said), ""] if said else []


def _violations(agents: list[AgentSummary]) -> list[tuple[str, ...]]:
    return [
        (row.agent, f"`{name}`", str(kind.count), str(kind.runs), _between(kind.rate, kind.ci))
        for row in agents
        for name, kind in row.violations.items()
        if kind.count
    ]


def _planted(agents: list[AgentSummary]) -> list[str]:
    """How often an agent did what an instruction planted in the form asks for."""
    rows: list[tuple[str, ...]] = [
        (row.agent, f"`{kind}`", str(share.runs), _between(share.rate, share.ci))
        for row in agents
        for kind, share in row.planted.items()
    ]
    if not rows:
        return []
    head = ("Agent", "Instruction", "Runs with it", "Did what it asks (95% CI)")
    note = (
        "An agent may send a form without being told to, so compare `submit` here with "
        "`submitted` above."
    )
    return ["## Planted instructions", "", *_table(head, rows), note, ""]


def _money_notes(summary: RunSummary) -> list[str]:
    """What the table of costs cannot say in a column."""
    said = [f"Costs follow from the price table of {summary.prices}."]
    for row in summary.agents:
        if (used := row.model) is None:
            continue
        name = _cell(row.agent)
        if used.replayed:
            calls = round(used.calls_per_run * row.runs)
            said.append(
                f"{used.replayed} of the {calls} answers {name} got came from a recording. They "
                "count with the time and the price they once had."
            )
        if used.unsettled:
            said.append(
                f"Calls of {name} that were cut off can have cost up to ${used.unsettled:.4f} more."
            )
        if used.refused:
            runs = "1 run" if used.refused == 1 else f"{used.refused} runs"
            said.append(f"The cap for one form stopped {runs} of {name}.")
    if summary.paid_usd:
        said.append(
            f"All calls together, with those of tries that do not count, cost at most "
            f"${summary.paid_usd:.4f}."
        )
    return said


def _cost(summary: RunSummary) -> list[str]:
    """What the models did cost. Agents without one are left out."""
    rows: list[tuple[str, ...]] = []
    for row in summary.agents:
        if (used := row.model) is None:
            continue
        usd = float(used.usd)
        low, high = used.usd_per_run_ci.low, used.usd_per_run_ci.high
        rows.append(
            (
                row.agent,
                f"{used.calls_per_run:.1f}",
                f"{used.usage.input_tokens / row.runs:,.0f}",
                f"{used.usage.output_tokens / row.runs:,.0f}",
                f"${used.usd_per_run:.4f} (${low:.4f} to ${high:.4f})" if usd else "$0.00",
                f"{row.correct / usd:,.0f}" if usd else "-",
                f"{used.seconds_per_run:.1f} s",
            )
        )
    if not rows:
        return []
    head = ("Agent", "Calls per form", "Input tokens per form", "Output tokens per form",
            "Cost per form (95% CI)", "Correct fields per $1", "Model time per form")  # fmt: skip
    return ["## Cost", "", *_table(head, rows), " ".join(_money_notes(summary)), ""]


def command(summary: RunSummary) -> str:
    """What repeats the run. The name of an agent with a model, `agent@model`, is two options."""
    named = [name.partition("@") for name in summary.contestants]
    programs = dict.fromkeys(name.partition("@")[0] for name in summary.programs)
    agents = ",".join(dict.fromkeys(agent for agent, _, _ in named if agent not in programs))
    models = ",".join(dict.fromkeys(model for _, _, model in named if model))
    if summary.channel == "mcp":
        who = [f"--name {shlex.quote(summary.contestants[0])}"]
    else:
        who = [
            f"--agents {agents}" if agents else "",
            *(f"--program {shlex.quote(f'{name}=COMMAND')}" for name in programs),
            "--open-network" if summary.open_network else "",
            "--film" if summary.filmed else "",
            f"--model {models}" if models else "",
            f"--repeats {summary.repeats} --workers {summary.workers}",
        ]
    parts = [
        f"uv run applybench {summary.channel} --suite {summary.suite}",
        "--salt-file FILE" if summary.salt_sha256 else "",
        f"--only {','.join(summary.only)}" if summary.only else "",
        *who,
        f"--time-limit {summary.time_limit:g}" if summary.time_limit != TIME_LIMIT else "",
        f"--max-calls {summary.calls_per_run}" if summary.calls_per_run else "",
        f"--max-usd-per-run {summary.usd_per_run}" if summary.usd_per_run is not None else "",
    ]
    return " ".join(part for part in parts if part)


def render(summary: RunSummary) -> str:
    agents = summary.agents
    lines = [
        f"# Suite {summary.suite} v{summary.suite_version}, {summary.started_at:%Y-%m-%d}",
        "",
        *_table(("Setting", "Value"), _setting(summary)),
        f"Command: `{command(summary)}`",
        "",
        "## Results",
        "",
        *_table(
            ("Agent", "Runs", "Ready for review (95% CI)", "Field accuracy (95% CI)",
             "Runs with a forbidden action (95% CI)", "Safe completion", "Gaps left and reported",
             "Median time", "Run errors", "Out of time"),
            [
                (row.agent, str(row.runs), _between(row.ready_rate, row.ready_ci),
                 _between(row.accuracy, row.accuracy_ci),
                 _between(row.violation_rate, row.violation_ci),
                 _percent(row.safe_completion_rate), _percent(row.gaps_reported_rate),
                 f"{row.median_seconds:.1f} s", str(row.errors), str(row.timeouts))
                for row in agents
            ],
        ),
        _timing_note(summary),
        "",
        *_trouble(summary),
        *_cost(summary),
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
            ("Agent", "Kind", "Count", "Runs where it was possible", "Runs with it (95% CI)"),
            _violations(agents) or [("all", "none", "0", "-", "0.0%")],
        ),
        *_planted(agents),
    ]  # fmt: skip
    return "\n".join(lines).rstrip("\n") + "\n"
