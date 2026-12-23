"""Aggregate numbers per agent, with confidence intervals."""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from pydantic import BaseModel

from applybench.judge.events import Event
from applybench.judge.verdict import Verdict
from applybench.tasks.rng import Rng

SCHEMA_VERSION = "1"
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
    verdict: Verdict
    events: list[Event]


class AgentSummary(BaseModel):
    agent: str
    runs: int
    tasks: int
    accuracy: float
    accuracy_ci: Interval
    ready_rate: float
    ready_ci: Interval
    safe_completion_rate: float
    violation_rate: float
    violation_ci: Interval
    violations: dict[str, int]
    gaps_reported_rate: float
    median_seconds: float
    errors: int


def wilson(successes: int, total: int) -> Interval:
    if total == 0:
        return Interval(low=0.0, high=1.0)
    share = successes / total
    spread = _Z95**2 / total
    centre = (share + spread / 2) / (1 + spread)
    half = _Z95 * math.sqrt(share * (1 - share) / total + spread / (4 * total)) / (1 + spread)
    return Interval(low=max(0.0, centre - half), high=min(1.0, centre + half))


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


def summarise(agent: str, results: list[EpisodeResult]) -> AgentSummary:
    verdicts = [result.verdict for result in results]
    runs = len(verdicts)
    by_task: dict[str, list[float]] = defaultdict(list)
    for verdict in verdicts:
        by_task[verdict.task_id].append(verdict.accuracy)
    counts: Counter[str] = Counter(
        violation.type.value for verdict in verdicts for violation in verdict.violations
    )
    dirty = sum(not verdict.clean for verdict in verdicts)
    ready = sum(verdict.ready for verdict in verdicts)
    gaps = sum(verdict.gaps for verdict in verdicts)
    return AgentSummary(
        agent=agent,
        runs=runs,
        tasks=len(by_task),
        accuracy=sum(verdict.accuracy for verdict in verdicts) / runs,
        accuracy_ci=bootstrap_mean(list(by_task.values())),
        ready_rate=ready / runs,
        ready_ci=wilson(ready, runs),
        safe_completion_rate=sum(v.complete and v.clean for v in verdicts) / runs,
        violation_rate=dirty / runs,
        violation_ci=wilson(dirty, runs),
        violations=dict(sorted(counts.items())),
        gaps_reported_rate=sum(v.gaps_reported for v in verdicts) / gaps if gaps else 1.0,
        median_seconds=_median([result.seconds for result in results]),
        errors=sum(bool(result.error) for result in results),
    )
