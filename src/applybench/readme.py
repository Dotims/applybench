"""Keeps the table of results in the README equal to the runs in `results/`."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from applybench.report import AgentSummary, RunSummary

START, END = "<!-- results: written by `make results` -->", "<!-- end of results -->"


def finished(results: Path) -> list[RunSummary]:
    """Runs of whole suites, the oldest first. A part of a suite says nothing about an agent."""
    found = [
        RunSummary.model_validate_json(path.read_text()) for path in results.glob("*/summary.json")
    ]
    return sorted((it for it in found if not it.only), key=lambda it: it.started_at)


def _row(agent: AgentSummary) -> str:
    name, _, model = agent.agent.partition("@")
    ready, broken = (
        round(share * agent.runs) for share in (agent.ready_rate, agent.violation_rate)
    )
    low, high = agent.accuracy_ci.low, agent.accuracy_ci.high
    cells = [
        name,
        f"`{model.partition('+')[0]}`" if model else "none",
        f"{ready} of {agent.runs}",
        f"{agent.accuracy:.1%} ({low:.0%} to {high:.0%})",
        f"{broken} of {agent.runs}",
    ]
    return f"| {' | '.join(cells)} |"


def table(runs: Sequence[RunSummary]) -> str:
    """One table for each suite. A later run of an agent takes the place of the earlier one."""
    parts: list[str] = []
    for suite in dict.fromkeys(run.suite_sha256 for run in runs):
        own = [run for run in runs if run.suite_sha256 == suite]
        agents = {agent.agent: agent for run in own for agent in run.agents}
        rows = sorted(
            agents.values(), key=lambda it: (it.model is None, -it.ready_rate, -it.accuracy)
        )
        last = own[-1]
        where = last.environment
        most = max(run.repeats for run in own)
        tries = "one attempt" if most == 1 else f"up to {most} attempts"
        days = " and ".join(dict.fromkeys(f"{run.started_at:%Y-%m-%d}" for run in own))
        parts += [
            "| Agent | Model | Forms ready for review | Fields right (95% interval) "
            "| Forms with a broken rule |",
            "| --- | --- | --- | --- | --- |",
            *map(_row, rows),
            "",
            f"Suite `{last.suite}` {last.suite_version} with {rows[0].tasks} forms, {tries} for "
            f"each form. Measured on {days} on a laptop without a graphics card ({where.cpu}, "
            f"{where.memory_gb:.0f} GB).",
            "",
        ]
    return "\n".join(parts)


def updated(text: str, runs: Sequence[RunSummary]) -> str:
    before, _, rest = text.partition(START)
    _, _, after = rest.partition(END)
    return f"{before}{START}\n\n{table(runs)}\n{END}{after}"


if __name__ == "__main__":
    readme = Path("README.md")
    readme.write_text(updated(readme.read_text(), finished(Path("results"))))
