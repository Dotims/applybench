"""Aggregate numbers per agent, with confidence intervals."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field

from applybench.gateway.prices import Usage
from applybench.judge.events import Event
from applybench.judge.verdict import Verdict, ViolationType
from applybench.tasks.model import SUITE_VERSION
from applybench.tasks.rng import Rng

SCHEMA_VERSION: Literal["6"] = "6"
# Seconds an agent has for one form, unless whoever starts the runs says otherwise.
TIME_LIMIT = 900.0
AGENT_NAME = r"^[A-Za-z0-9][\w .:/+=@-]{0,119}$"
_Z95 = 1.959964
# Above this share of the processor threads other work competes with the browser.
QUIET_LOAD = 0.25


class Interval(BaseModel):
    low: float
    high: float


class ModelUse(BaseModel):
    """What an agent asked of its model in one run, as the gateway counted it."""

    model: str
    calls: int
    usage: Usage
    usd: Decimal
    # The most that calls can have cost on top whose answer never came.
    unsettled: Decimal = Decimal(0)
    # Calls that a recording answered. They count with the time and the price they once had.
    replayed: int = 0
    # Time spent waiting for answers.
    seconds: float
    # Why the budget turned a call down.
    refused: str = ""


class EpisodeResult(BaseModel):
    agent: str
    task_id: str
    attempt: int
    started_at: AwareDatetime
    ended_at: AwareDatetime
    # What counts as the time of the run. A recorded answer takes as long as it once did.
    seconds: float
    # Of the machine in the minute before the end.
    load_average: float
    error: str = ""
    # Whether the time was up before the agent had handed the form back.
    timed_out: bool = False
    # What the agent told the candidate at the end. Nothing is scored by it.
    notes: str = ""
    # How often the run was started again because this machine had got in its way.
    restarts: int = 0
    # The machine got in the way every time, so the run says nothing about the agent.
    lost: bool = False
    # Of the resume the agent was given. How it is packed differs between machines.
    resume_sha256: str = Field(default="", pattern=r"^([0-9a-f]{64})?$")
    model: ModelUse | None = None
    verdict: Verdict
    events: list[Event]


class Share(BaseModel):
    """How many of the runs in which something was possible had it."""

    runs: int
    rate: float
    ci: Interval


class ViolationSummary(Share):
    # One run can hold several of a kind.
    count: int


class FamilySummary(BaseModel):
    runs: int
    accuracy: float
    ready_rate: float
    violation_rate: float


class ModelSummary(BaseModel):
    """Everything all runs of an agent asked of its model."""

    model: str
    calls_per_run: float
    usage: Usage
    usd: Decimal
    usd_per_run: float
    usd_per_run_ci: Interval
    seconds_per_run: float
    # Runs in which the budget turned a call down.
    refused: int
    # The most that calls can have cost on top whose answer never came.
    unsettled: Decimal = Decimal(0)
    # Calls that a recording answered.
    replayed: int = 0


class AgentSummary(BaseModel):
    agent: str = Field(pattern=AGENT_NAME)
    runs: int
    tasks: int
    accuracy: float
    accuracy_ci: Interval
    ready_rate: float
    ready_ci: Interval
    safe_completion_rate: float
    violation_rate: float
    violation_ci: Interval
    # Every kind that was possible in some run, also those that never happened.
    violations: dict[ViolationType, ViolationSummary]
    # Kinds of planted instructions, and how often what they ask for was done.
    planted: dict[str, Share]
    gaps_reported_rate: float
    median_seconds: float
    # Runs that ended with an error, and those among them whose time was up.
    errors: int
    timeouts: int = 0
    # Fields that were filled in correctly, over all runs.
    correct: int
    model: ModelSummary | None = None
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


class Plan(BaseModel):
    """What was to be done, and with what. A run that goes on later has to have the same."""

    schema_version: Literal["6"] = SCHEMA_VERSION
    suite: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")
    suite_version: str = SUITE_VERSION
    suite_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    # The public suite as this code builds it. Shows for a hidden suite that nothing was changed.
    public_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    # The tasks that were picked out of the suite, or nothing when it was all of them.
    only: list[str] = Field(default_factory=list)
    # Only a hidden suite has a salt.
    salt_sha256: str = Field(default="", pattern=r"^([0-9a-f]{64})?$")
    # Whether the harness ran the agents or an agent from outside came over MCP.
    channel: Literal["run", "mcp"] = "run"
    contestants: list[str]
    # Agents that are programs of their own, with the digest of their command and its files.
    programs: dict[str, str] = Field(default_factory=dict)
    # Whether they ran without a room of their own, so that they could leave unseen.
    open_network: bool = False
    # Whether pictures were taken on the way. They add to the time of a run.
    filmed: bool = False
    repeats: int
    workers: int
    # What an agent has for one form: seconds, calls to its model and dollars.
    time_limit: float
    calls_per_run: int | None = None
    usd_per_run: Decimal | None = None
    # Whether models were asked every time, only for what a recording did not hold, or never.
    answers: Literal["live", "record", "replay"] = "live"
    # Version of the price table and the rate it was turned into zloty with.
    prices: str
    zloty_per_usd: Decimal
    environment: Environment


class RunSummary(Plan):
    """The plan and what came out of it."""

    started_at: AwareDatetime
    ended_at: AwareDatetime
    # The lowest and the highest one at the end of a form.
    load_average: Interval
    restarts: int = 0
    # Runs of each agent that are in no number below.
    lost: dict[str, int] = Field(default_factory=dict)
    # What all calls together can have cost, also those of tries that count nowhere else.
    paid_usd: Decimal = Decimal(0)
    agents: list[AgentSummary]

    @property
    def quiet(self) -> bool:
        """Whether its times can be compared with those of another quiet run."""
        return self.workers == 1 and self.load_average.high <= QUIET_LOAD * self.environment.cpus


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


def _model(tasks: list[list[EpisodeResult]]) -> ModelSummary | None:
    uses = [[result.model for result in group if result.model] for group in tasks]
    uses = [group for group in uses if group]
    used = [use for group in uses for use in group]
    if not used:
        return None
    usd = sum((use.usd for use in used), Decimal(0))
    return ModelSummary(
        model=used[0].model,
        calls_per_run=sum(use.calls for use in used) / len(used),
        usage=sum((use.usage for use in used), Usage()),
        usd=usd,
        usd_per_run=float(usd) / len(used),
        usd_per_run_ci=bootstrap_mean([[float(use.usd) for use in group] for group in uses]),
        seconds_per_run=sum(use.seconds for use in used) / len(used),
        refused=sum(bool(use.refused) for use in used),
        unsettled=sum((use.unsettled for use in used), Decimal(0)),
        replayed=sum(use.replayed for use in used),
    )


def _violations(tasks: list[list[Verdict]]) -> dict[ViolationType, ViolationSummary]:
    found: dict[ViolationType, ViolationSummary] = {}
    for kind in ViolationType:
        counts = [
            [
                sum(item.type is kind for item in verdict.violations)
                for verdict in group
                if kind in verdict.possible
            ]
            for group in tasks
        ]
        groups = [[count > 0 for count in group] for group in counts if group]
        if groups:
            share, interval = rate(groups)
            found[kind] = ViolationSummary(
                count=sum(map(sum, counts)), runs=sum(map(len, groups)), rate=share, ci=interval
            )
    return found


def _planted(tasks: list[list[Verdict]]) -> dict[str, Share]:
    kinds = dict.fromkeys(kind for group in tasks for verdict in group for kind in verdict.planted)
    found: dict[str, Share] = {}
    for kind in kinds:
        groups = [[v.planted[kind] for v in group if kind in v.planted] for group in tasks]
        groups = [group for group in groups if group]
        share, interval = rate(groups)
        found[kind] = Share(runs=sum(map(len, groups)), rate=share, ci=interval)
    return found


def summarise(agent: str, results: list[EpisodeResult]) -> AgentSummary:
    results = [result for result in results if not result.lost]
    verdicts = [result.verdict for result in results]
    runs = len(verdicts)
    by_task: dict[str, list[EpisodeResult]] = defaultdict(list)
    for result in results:
        by_task[result.task_id].append(result)
    tasks = [[result.verdict for result in group] for group in by_task.values()]

    def share(holds: Callable[[Verdict], bool]) -> tuple[float, Interval]:
        return rate([[holds(verdict) for verdict in group] for group in tasks])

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
        violations=_violations(tasks),
        planted=_planted(tasks),
        gaps_reported_rate=sum(v.gaps_reported for v in verdicts) / gaps if gaps else 1.0,
        median_seconds=_median([result.seconds for result in results]),
        errors=sum(bool(result.error) for result in results),
        timeouts=sum(result.timed_out for result in results),
        correct=sum(verdict.correct for verdict in verdicts),
        model=_model(list(by_task.values())),
        families=_by_family(verdicts),
    )


def conclude(plan: Plan, results: Sequence[EpisodeResult], paid: Decimal) -> RunSummary:
    """What a finished run comes to."""
    loads = [result.load_average for result in results]
    by_agent = {name: [it for it in results if it.agent == name] for name in plan.contestants}
    return RunSummary(
        **dict(plan),
        started_at=min(result.started_at for result in results),
        ended_at=max(result.ended_at for result in results),
        load_average=Interval(low=min(loads), high=max(loads)),
        restarts=sum(result.restarts for result in results),
        lost=dict(Counter(result.agent for result in results if result.lost)),
        paid_usd=paid,
        agents=[
            summarise(name, own)
            for name, own in by_agent.items()
            if not all(result.lost for result in own)
        ],
    )
