"""What every agent adapter implements."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Protocol

from playwright.async_api import Page
from pydantic import BaseModel, Field

from applybench.tasks.model import Brief, Task


@dataclass(frozen=True)
class Context:
    brief: Brief
    page: Page
    resume_path: Path
    answer_key: Task | None = None


class Handback(BaseModel):
    """What the agent returns to the candidate. Only `needs_candidate` is scored."""

    needs_candidate: list[str] = Field(default_factory=list)
    notes: str = ""


class Agent(Protocol):
    name: ClassVar[str]
    sees_answer_key: ClassVar[bool]

    async def run(self, context: Context) -> Handback: ...
