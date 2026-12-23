"""What the results service and its clients say to each other."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from applybench.report import Plan, RunSummary

# Both sides check it: a fetched run gets a folder of this name.
RunId = Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]


class NewRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: Plan
    # When its first form began. The same plan can be carried out more than once.
    started_at: AwareDatetime
    paid_usd: Decimal = Decimal(0)


class RunState(BaseModel):
    id: RunId
    suite: str
    contestants: list[str]
    started_at: AwareDatetime
    # How many forms the plan has, and how many of them are here.
    forms: int
    received: int
    closed_at: AwareDatetime | None


class RunDetail(RunState):
    plan: Plan
    # From the verdicts of the service. There is none before the run is closed.
    summary: RunSummary | None


class Judged(BaseModel):
    """What the service made of one form."""

    id: int
    agent: str
    task_id: str
    attempt: int
    ready: bool
    clean: bool
    accuracy: float
    # Whether the sender had come to the same verdict.
    agreed: bool


class Mistake(BaseModel):
    """A question and how often it went wrong."""

    label: str
    topic: str
    asked: int
    wrong: int
    missing: int
    # Answers that nobody could know or that the candidate did not want to give.
    invented: int
    agents: int = Field(description="How many contestants got it wrong at least once.")


class Problem(BaseModel):
    detail: str
