"""What every agent adapter implements."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Protocol

from playwright.async_api import Page
from pydantic import BaseModel, Field

from applybench.tasks.model import Brief, Task


@dataclass(frozen=True)
class Model:
    """A chat completions endpoint. The key is good for one run."""

    base_url: str
    api_key: str
    name: str


@dataclass(frozen=True)
class Context:
    brief: Brief
    page: Page
    resume_path: Path
    answer_key: Task | None = None
    model: Model | None = None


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
