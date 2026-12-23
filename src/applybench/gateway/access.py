"""Which agent runs on which model, and what that may cost."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import httpx

from applybench.agents.base import Model
from applybench.gateway.budget import Budget, Ledger
from applybench.gateway.prices import PriceTable
from applybench.gateway.providers import PROVIDERS, ModelRef, Provider
from applybench.gateway.proxy import LONGEST_ANSWER, Gateway, Session
from applybench.gateway.recording import Mode, Recording

# A small model on a busy processor can take minutes for one answer.
CALL_TIMEOUT = 900.0


@dataclass(frozen=True)
class Access:
    """What the person who starts a suite allows. Agents that are not listed get no model."""

    models: Mapping[str, ModelRef]
    mode: Mode = Mode.LIVE
    recording: Path | None = None
    usd: Decimal | None = None
    usd_per_run: Decimal | None = None
    calls_per_run: int | None = None
    longest_answer: int = LONGEST_ANSWER
    providers: Mapping[str, Provider] | None = None

    @asynccontextmanager
    async def gateway(self, prices: PriceTable, ledger: Ledger) -> AsyncIterator[Gateway]:
        async with httpx.AsyncClient(timeout=CALL_TIMEOUT) as client:
            yield Gateway(
                client,
                prices,
                budget=Budget(usd=self.usd, ledger=ledger),
                mode=self.mode,
                recording=Recording(self.recording) if self.recording else None,
                providers=self.providers or PROVIDERS,
            )


@dataclass(frozen=True)
class Models:
    """The gateway of a running suite, as the runs see it."""

    access: Access
    gateway: Gateway
    origin: str

    def session(
        self, agent: str, attempt: int, limit: float, spent: Decimal = Decimal(0)
    ) -> Session | None:
        """`spent` is what earlier tries of the same run have cost. They share its cap."""
        model = self.access.models.get(agent)
        if model is None:
            return None
        budget = Budget(self.access.usd_per_run, self.access.calls_per_run, spent)
        return Session(model, budget, attempt, self.access.longest_answer, time_limit=limit)

    @asynccontextmanager
    async def opened(self, session: Session | None) -> AsyncIterator[Model | None]:
        """The way to the model while the agent works, and nothing after that."""
        if session is None:
            yield None
            return
        key = self.gateway.open(session)
        try:
            yield Model(f"{self.origin}/v1", key, session.model.model, session.model.provider)
        finally:
            await self.gateway.close(key)
