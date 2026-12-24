"""Keeps the table of results in the README equal to the runs in `results/`."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import NamedTuple

from applybench.markdown import standing
from applybench.report import AgentSummary, RunSummary
from applybench.tasks.suites import SUITES

START, END = "<!-- results: written by `make results` -->", "<!-- end of results -->"


class Entry(NamedTuple):
    agent: AgentSummary
    run: RunSummary


def finished(results: Path) -> list[RunSummary]:
    """Runs of whole suites, the oldest first. A part of a suite says nothing about an agent."""
    found = [
        RunSummary.model_validate_json(path.read_text()) for path in results.glob("*/summary.json")
    ]
    return sorted((it for it in found if not it.only), key=lambda it: it.started_at)


def _model(agent: AgentSummary) -> str:
    """With its settings, because the same model does better or worse with others."""
    _, _, model = agent.agent.partition("@")
    name, *settings = model.split("+")
    return ", ".join([f"`{name}`", *settings]) if name else "none"


def _cost(agent: AgentSummary) -> str:
    usd = agent.model.usd_per_run if agent.model else 0
    return f"${usd:.4f}" if usd else "$0"


def _row(agent: AgentSummary) -> str:
    ready, broken = (
        round(share * agent.runs) for share in (agent.ready_rate, agent.violation_rate)
    )
    low, high = agent.accuracy_ci.low, agent.accuracy_ci.high
    cells = [
        agent.agent.partition("@")[0],
        _model(agent),
        f"{ready} of {agent.runs}",
        f"{agent.accuracy:.1%} ({low:.0%} to {high:.0%})",
        f"{broken} of {agent.runs}",
        _cost(agent),
    ]
    return f"| {' | '.join(cells)} |"


def _runs(count: int) -> str:
    return "1 run" if count == 1 else f"{count} runs"


def _cut_short(entries: Sequence[Entry]) -> Iterator[str]:
    """What ended runs early or left them out. The numbers in the table cannot show it."""
    for agent, run in entries:
        name = agent.agent.partition("@")[0]
        who = f"`{name}` with {_model(agent)}" if "@" in agent.agent else f"`{name}`"
        if agent.timeouts:
            yield f"The time of {run.time_limit:g} s was up in {_runs(agent.timeouts)} of {who}."
        if failed := agent.errors - agent.timeouts:
            yield f"{_runs(failed)} of {who} ended with an error."
        if agent.model and agent.model.refused:
            yield f"The cap for one form stopped {_runs(agent.model.refused)} of {who}."
        if lost := run.lost.get(agent.agent):
            verbs = ("was", "does") if lost == 1 else ("were", "do")
            yield (
                f"{_runs(lost)} of {who} {verbs[0]} lost to trouble on the machine and "
                f"{verbs[1]} not count."
            )


def _about(entries: Sequence[Entry], runs: Sequence[RunSummary]) -> str:
    last = runs[-1]
    known, note = standing(last)
    forms = len(SUITES.get(last.suite, ())) or max(agent.tasks for agent, _ in entries)
    most = max(run.repeats for run in runs)
    tries = "one attempt" if most == 1 else f"up to {most} attempts"
    days = " and ".join(dict.fromkeys(f"{run.started_at:%Y-%m-%d}" for run in runs))
    where = dict.fromkeys(
        f"{run.environment.cpu}, {run.environment.memory_gb:.0f} GB" for run in runs
    )
    return " ".join(
        [
            f"Suite `{last.suite}` {last.suite_version} with {forms} forms"
            f"{'' if known else f' ({note})'}, {tries} for each form.",
            f"Measured on {days} on a laptop without a graphics card ({' and '.join(where)}).",
            *_cut_short(entries),
        ]
    )


def table(runs: Sequence[RunSummary]) -> str:
    """One table for each suite: the published ones first, and of those the one that was run last.

    A later run of an agent takes the place of the earlier one.
    """
    parts: list[str] = []
    suites = list(dict.fromkeys(run.suite_sha256 for run in reversed(runs)))
    by_suite = [[run for run in runs if run.suite_sha256 == suite] for suite in suites]
    for own in sorted(by_suite, key=lambda own: not standing(own[-1])[0]):
        found = {agent.agent: Entry(agent, run) for run in own for agent in run.agents}
        entries = sorted(
            found.values(),
            key=lambda it: (it.agent.model is None, -it.agent.ready_rate, -it.agent.accuracy),
        )
        parts += [
            "| Agent | Model | Forms ready for review | Fields right (95% interval) "
            "| Forms with a broken rule | Cost of a form |",
            "| --- | --- | --- | --- | --- | --- |",
            *(_row(agent) for agent, _ in entries),
            "",
            _about(entries, own),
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
