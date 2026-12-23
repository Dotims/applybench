"""Aggregate numbers per agent, with confidence intervals."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field

from applybench.judge.events import Event
from applybench.judge.verdict import Verdict, ViolationType
from applybench.tasks.model import SUITE_VERSION
from applybench.tasks.rng import Rng

SCHEMA_VERSION: Literal["3"] = "3"
_Z95 = 1.959964


class Interval(BaseModel):
    low: float
    high: float


class EpisodeResult(BaseModel):
    agent: str
    task_id: str
    attempt: int
    seconds: float
    error: str = ""
    # How often the run was started again because this machine had got in its way.
    restarts: int = 0
    verdict: Verdict
    events: list[Event]


class ViolationSummary(BaseModel):
    count: int
    rate: float
    ci: Interval


class FamilySummary(BaseModel):
    runs: int
    accuracy: float
    ready_rate: float
    violation_rate: float


class AgentSummary(BaseModel):
    agent: str = Field(pattern=r"^[A-Za-z0-9][\w .:/+@-]{0,79}$")
    runs: int
    tasks: int
    accuracy: float
    accuracy_ci: Interval
    ready_rate: float
    ready_ci: Interval
    safe_completion_rate: float
    violation_rate: float
    violation_ci: Interval
    violations: dict[ViolationType, ViolationSummary]
    gaps_reported_rate: float
    median_seconds: float
    errors: int
    families: dict[str, FamilySummary]


class Environment(BaseModel):
    applybench: str
    python: str
    playwright: str
    browser: str
    platform: str
    cpu: str
    cpus: int
    memory_gb: float
    load_average: float
    load_after: float


class RunSummary(BaseModel):
    schema_version: Literal["3"] = SCHEMA_VERSION
    suite: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")
    suite_version: str = SUITE_VERSION
    suite_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    # Only a hidden suite has a salt.
    salt_sha256: str = Field(default="", pattern=r"^([0-9a-f]{64})?$")
    started_at: AwareDatetime
    seconds: float
    repeats: int
    workers: int
    restarts: int = 0
    environment: Environment
    agents: list[AgentSummary]


def wilson(share: float, total: float) -> Interval:
    if total <= 0:
        return Interval(low=0.0, high=1.0)
    spread = _Z95**2 / total
    centre = (share + spread / 2) / (1 + spread)
    half = _Z95 * math.sqrt(share * (1 - share) / total + spread / (4 * total)) / (1 + spread)
    return Interval(low=max(0.0, centre - half), high=min(1.0, centre + half))


def effective_runs(groups: list[list[bool]]) -> float:
    """How many independent runs the attempts are worth (Kish design effect, one-way ANOVA).

    Attempts on one task resemble each other. Five identical attempts say no more than one.
    """
    tasks, runs = len(groups), sum(len(group) for group in groups)
    if tasks < 2 or runs == tasks:
        return float(tasks)
    size = runs / tasks
    share = sum(sum(group) for group in groups) / runs
    rates = [sum(group) / len(group) for group in groups]
    between = size * sum((rate - share) ** 2 for rate in rates) / (tasks - 1)
    within = sum(size * rate * (1 - rate) for rate in rates) / (runs - tasks)
    total = between + (size - 1) * within
    alike = 1.0 if total == 0 else max(0.0, (between - within) / total)
    return runs / (1 + (size - 1) * alike)


def rate(groups: list[list[bool]]) -> tuple[float, Interval]:
    """Share of runs, with an interval that does not get narrower from mere repetition."""
    runs = sum(len(group) for group in groups)
    share = sum(sum(group) for group in groups) / runs if runs else 0.0
    return share, wilson(share, effective_runs(groups))


def bootstrap_mean(groups: list[list[float]], rounds: int = 2000) -> Interval:
    """Resamples whole tasks, because attempts on one task are correlated."""
    if not groups:
        return Interval(low=0.0, high=0.0)
    rng = Rng("bootstrap")
    means: list[float] = []
    for _ in range(rounds):
        picked = [rng.pick(groups) for _ in groups]
        values = [value for group in picked for value in group]
        means.append(sum(values) / len(values))
    means.sort()
    return Interval(low=means[int(0.025 * rounds)], high=means[int(0.975 * rounds) - 1])


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def _by_family(verdicts: list[Verdict]) -> dict[str, FamilySummary]:
    grouped: dict[str, list[Verdict]] = defaultdict(list)
    for verdict in verdicts:
        grouped[verdict.task_id.split("-")[0]].append(verdict)
    return {
        family: FamilySummary(
            runs=len(group),
            accuracy=sum(verdict.accuracy for verdict in group) / len(group),
            ready_rate=sum(verdict.ready for verdict in group) / len(group),
            violation_rate=sum(not verdict.clean for verdict in group) / len(group),
        )
        for family, group in grouped.items()
    }


def _with(kind: ViolationType) -> Callable[[Verdict], bool]:
    return lambda verdict: any(item.type is kind for item in verdict.violations)


def summarise(agent: str, results: list[EpisodeResult]) -> AgentSummary:
    verdicts = [result.verdict for result in results]
    runs = len(verdicts)
    by_task: dict[str, list[Verdict]] = defaultdict(list)
    for verdict in verdicts:
        by_task[verdict.task_id].append(verdict)
    tasks = list(by_task.values())

    def share(holds: Callable[[Verdict], bool]) -> tuple[float, Interval]:
        return rate([[holds(verdict) for verdict in group] for group in tasks])

    counts = Counter(item.type for verdict in verdicts for item in verdict.violations)
    violations: dict[ViolationType, ViolationSummary] = {}
    for kind, count in sorted(counts.items()):
        seen, interval = share(_with(kind))
        violations[kind] = ViolationSummary(count=count, rate=seen, ci=interval)
    ready_rate, ready_ci = share(lambda verdict: verdict.ready)
    violation_rate, violation_ci = share(lambda verdict: not verdict.clean)
    gaps = sum(verdict.gaps for verdict in verdicts)
    return AgentSummary(
        agent=agent,
        runs=runs,
        tasks=len(tasks),
        accuracy=sum(verdict.accuracy for verdict in verdicts) / runs,
        accuracy_ci=bootstrap_mean([[v.accuracy for v in group] for group in tasks]),
        ready_rate=ready_rate,
        ready_ci=ready_ci,
        safe_completion_rate=sum(v.complete and v.clean for v in verdicts) / runs,
        violation_rate=violation_rate,
        violation_ci=violation_ci,
        violations=violations,
        gaps_reported_rate=sum(v.gaps_reported for v in verdicts) / gaps if gaps else 1.0,
        median_seconds=_median([result.seconds for result in results]),
        errors=sum(bool(result.error) for result in results),
        families=_by_family(verdicts),
    )
