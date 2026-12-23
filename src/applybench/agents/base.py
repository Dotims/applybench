"""What every agent adapter implements."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar, Protocol

from opentelemetry.trace import NoOpTracer, Tracer
from playwright.async_api import Page
from pydantic import BaseModel, Field

from applybench.camera import Camera
from applybench.tasks.model import Brief, Task

# Seconds an agent has for one form, unless whoever starts the runs says otherwise.
TIME_LIMIT = 900.0
# The header in which an answer says how long the model took. A replay says the same again.
TOOK = "x-applybench-seconds"


@dataclass(frozen=True)
class Model:
    """The gateway as an agent reaches it. The key is good for one run."""

    base_url: str
    api_key: str
    name: str
    # Whose model it is. Vendors have protocols of their own next to chat completions.
    provider: str = ""


@dataclass(frozen=True)
class Context:
    brief: Brief
    page: Page
    resume_path: Path
    # Seconds until the run is cut off. What was not handed back by then is lost.
    time_limit: float
    answer_key: Task | None = None
    model: Model | None = None
    # Where a program from outside connects to the browser. Empty for agents that run in here.
    cdp_url: str = ""
    # Spans an agent starts with it become part of the trace of the run.
    tracer: Tracer = field(default_factory=NoOpTracer)
    # Only there when the run is to be shown later.
    camera: Camera | None = None


class Handback(BaseModel):
    """What the agent returns to the candidate. Only `needs_candidate` is scored.

    Remarks belong in `notes`: every entry of the list is read as the label of a field.
    """

    needs_candidate: list[str] = Field(default_factory=list)
    notes: str = ""


class Agent(Protocol):
    """`run` shares its event loop with the form server, so it must never block."""

    name: ClassVar[str]
    sees_answer_key: ClassVar[bool]

    async def run(self, context: Context) -> Handback: ...
