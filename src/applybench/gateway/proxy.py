"""One address in front of every model.

Agents of any origin get it together with a key that is good for one run. The gateway picks the
model, books the worst case against the budget, and keeps every answer. It speaks chat completions,
and next to that the protocol of the vendor whose model it is.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import secrets
import time
from collections.abc import Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, JsonValue
from starlette.datastructures import Headers

from applybench.agents.base import TOOK
from applybench.gateway.budget import Budget, BudgetError, Gauge, UnbilledError
from applybench.gateway.prices import PriceTable, Usage
from applybench.gateway.providers import PROVIDERS, ModelRef, Provider
from applybench.gateway.recording import (
    Asked,
    Json,
    Mode,
    Names,
    NotRecordedError,
    Recorded,
    Recording,
)
from applybench.gateway.wires import CHAT, WIRES, NoSettingError, NotPassedOnError, Wire

# Without a limit the cost of a call has no upper end.
LONGEST_ANSWER = 8192
TRY_AGAIN = frozenset({429, 500, 502, 503, 504, 529})
PAUSES = (1.0, 4.0, 15.0)
# These say that the account or the provider is at fault. Any other refusal is the agent's to read.
NOT_THE_AGENT = TRY_AGAIN | {401, 402, 403, 404}


class ProviderError(Exception):
    """No usable answer came back, but the provider may have worked and charged for it."""

    status = 502


class RefusedError(ProviderError, UnbilledError):
    """The provider turned the request down or could not be reached."""

    def __init__(self, reason: str, status: int = 502) -> None:
        super().__init__(reason)
        self.status = status


class EndedError(Exception):
    """The run was over before the answer came."""


class AllSpentError(BudgetError, UnbilledError):
    """All runs together have used up what they may cost, so this call was not made."""


class Call(BaseModel):
    """One answered request, as it goes into the result of a run."""

    started: float
    seconds: float
    # Time lost to a provider that was busy. It is not the agent's.
    waited: float = 0.0
    usage: Usage
    usd: Decimal
    replayed: bool = False


class Turn(NamedTuple):
    """A request and its answer, for whoever keeps the trace of a run."""

    provider: str
    call: Call
    request: Json
    answer: Json
    wire: Wire = CHAT


class Bill(NamedTuple):
    """What one call can cost at most, and what it costs by the count of the provider."""

    highest: Usage
    worst: Decimal
    cost: Callable[[Usage], Decimal]


@dataclass
class Session:
    """What one run may ask for, and what it has asked so far."""

    model: ModelRef
    budget: Budget = field(default_factory=Budget)
    attempt: int = 1
    longest_answer: int = LONGEST_ANSWER
    time_limit: float = math.inf
    names: Names = field(default_factory=lambda: Names({}))
    listener: Callable[[Turn], None] | None = None
    started: float = field(default_factory=time.monotonic)
    calls: list[Call] = field(default_factory=list)
    asked: Asked = field(default_factory=Asked)
    gauge: Gauge = field(default_factory=Gauge)
    # Time lost to a provider that was busy.
    waited: float = 0.0
    # Why the budget of the run turned a request down.
    refused: str = ""
    # Why the run says nothing about the agent.
    trouble: str = ""
    # Whether that stays so, whatever comes after it.
    spoiled: bool = False
    cut_short: bool = False
    over: bool = False
    working: set[asyncio.Task[Turn]] = field(default_factory=set)

    def __post_init__(self) -> None:
        self._before = self.budget.spent

    @property
    def whole(self) -> bool:
        """Whether the run had all of its money. An earlier try may have used some of it."""
        return not self._before

    @property
    def usd(self) -> Decimal:
        return sum((call.usd for call in self.calls), Decimal(0))

    @property
    def unsettled(self) -> Decimal:
        """What calls can have cost whose answer never came."""
        return self.budget.spent - self._before - self.usd

    def seconds(self) -> float:
        """The time the run has taken. An answer from the recording counts as long as it did."""
        recorded = sum(call.seconds for call in self.calls if call.replayed)
        passed = time.monotonic() - self.started + recorded - self.waited
        return max(passed, self.time_limit) if self.cut_short else passed

    def add(self, turn: Turn) -> None:
        self.calls.append(turn.call)
        if not self.spoiled:
            # The agent got over whatever had gone wrong before.
            self.trouble = ""
        if self.listener:
            self.listener(turn)

    def spoil(self, reason: str) -> None:
        """The agent did not get what it was promised, so its run cannot count any more."""
        self.trouble, self.spoiled = reason, True


class Gateway:
    def __init__(
        self,
        client: httpx.AsyncClient,
        prices: PriceTable,
        *,
        budget: Budget | None = None,
        mode: Mode = Mode.LIVE,
        recording: Recording | None = None,
        providers: Mapping[str, Provider] = PROVIDERS,
        today: date | None = None,
    ) -> None:
        if mode is not Mode.LIVE and recording is None:
            raise ValueError(f"the mode {mode} needs a place for the recording")
        self._client = client
        self._prices = prices
        # What all runs together may spend. Answers from a recording cost nothing here.
        self._budget = budget or Budget()
        self._mode = mode
        self._recording = recording
        self._providers = providers
        self._today = today
        self._sessions: dict[str, Session] = {}

    def open(self, session: Session) -> str:
        key = f"run-{secrets.token_urlsafe(24)}"
        self._sessions[key] = session
        session.over = False
        return key

    async def close(self, key: str) -> None:
        """Ends the run. An answer nobody waits for would keep a local model busy."""
        session = self._sessions.pop(key)
        session.over = True
        for work in session.working:
            work.cancel()
        await asyncio.gather(*session.working, return_exceptions=True)

    def session(self, headers: Headers) -> Session | None:
        """Every vendor has a header of its own for the key, and so have the clients they offer."""
        for name in ("authorization", "x-api-key", "x-goog-api-key"):
            if session := self._sessions.get(headers.get(name, "").removeprefix("Bearer ").strip()):
                return session
        return None

    def speaks(self, session: Session, wire: Wire) -> bool:
        return bool(self._providers[session.model.provider].address(wire.path))

    async def ask(self, session: Session, wire: Wire, body: Json) -> Turn:
        # The end can come between the key of a request and the rest of it.
        if session.over:
            raise EndedError("the run is over")
        work = asyncio.create_task(self._answer(session, wire, body))
        session.working.add(work)
        try:
            return await work
        except asyncio.CancelledError:
            if work.cancelled():
                raise EndedError("the run is over") from None
            raise
        finally:
            session.working.discard(work)

    async def _answer(self, session: Session, wire: Wire, body: Json) -> Turn:
        """Answers from the recording or from the provider, whichever the mode asks for."""
        provider = self._providers[session.model.provider]
        longest = min(session.longest_answer, wire.longest(body) or session.longest_answer)
        try:
            request = wire.request(body, session.model, provider, longest)
        except NoSettingError as failure:
            session.spoil(str(failure))
            raise
        told, around = wire.conversation(request)
        most = session.gauge.most(told, around, wire.hidden_tokens)
        try:
            bill = self._bill(session.model, most, longest)
        except LookupError as failure:
            session.spoil(str(failure))
            raise NotPassedOnError(str(failure)) from None
        try:
            with session.budget.booked(bill.worst) as booking:
                turn = await self._turn(session, wire, request, bill)
                booking.actual = turn.call.usd
        except AllSpentError:
            raise
        except BudgetError as refusal:
            session.refused = str(refusal)
            raise
        usage = turn.call.usage
        session.gauge.learn(told, around, usage.input_tokens + usage.output_tokens)
        session.add(turn)
        if session.seconds() > session.time_limit:
            await _never()
        return turn

    async def _turn(self, session: Session, wire: Wire, request: Json, bill: Bill) -> Turn:
        known = session.names.hide(request)
        place = self._place(session, known)
        recorded = self._recording.read(place) if self._recording and place else None
        if recorded and recorded.ends(session.time_limit):
            session.cut_short = True
            await _never()
        if recorded and recorded.response is not None:
            answer = session.names.show(recorded.response)
            call = Call(started=time.time(), seconds=recorded.seconds, usage=recorded.usage,
                        usd=bill.cost(recorded.usage), replayed=True)  # fmt: skip
            return Turn(session.model.provider, call, request, answer, wire)
        if self._mode is Mode.REPLAY:
            session.spoil("the recording does not hold what this run asked")
            raise NotRecordedError(session.trouble)

        started, waited = time.monotonic(), session.waited
        try:
            answer, call = await self._live(session, wire, request, bill)
        except asyncio.CancelledError:
            if session.seconds() >= session.time_limit:
                took = time.monotonic() - started - (session.waited - waited)
                self._keep(place, None, Usage(), took, session.time_limit)
            raise
        self._keep(place, session.names.hide(answer), call.usage, call.seconds)
        return Turn(session.model.provider, call, request, answer, wire)

    def _place(self, session: Session, known: Json) -> Path | None:
        before = session.asked.before(known)
        if self._recording is None or self._mode is Mode.LIVE:
            return None
        return self._recording.path(str(session.model), known, session.attempt, before)

    def _keep(
        self,
        place: Path | None,
        answer: Json | None,
        usage: Usage,
        seconds: float,
        time_limit: float | None = None,
    ) -> None:
        if self._recording and place:
            recorded = Recorded(
                response=answer, usage=usage, seconds=round(seconds, 3), time_limit=time_limit
            )
            self._recording.write(place, recorded)

    def _bill(self, model: ModelRef, prompt: int, answer: int) -> Bill:
        """By the prices of today. A long suite can see them change."""
        highest = Usage(input_tokens=prompt, output_tokens=answer)
        if not self._providers[model.provider].paid:
            return Bill(highest, Decimal(0), lambda _: Decimal(0))
        day = self._today or date.today()
        worst = self._prices.price(model.priced, day, prompt).highest(prompt, answer)
        return Bill(highest, worst, lambda usage: self._prices.cost(model.priced, usage, day))

    async def _live(
        self, session: Session, wire: Wire, request: Json, bill: Bill
    ) -> tuple[Json, Call]:
        try:
            with self._budget.booked(bill.worst) as booking:
                started, before = time.time(), session.waited
                answer, seconds = await self._ask(session, wire, request)
                waited = session.waited - before
                usage = wire.usage(answer)
                if usage:
                    booking.actual = bill.cost(usage)
        except BudgetError as refusal:
            session.spoil(f"the budget of all runs: {refusal}")
            raise AllSpentError(session.trouble) from None
        except ProviderError as failure:
            if failure.status in NOT_THE_AGENT:
                session.trouble = str(failure)
            raise
        return answer, Call(
            started=started,
            seconds=seconds,
            waited=round(waited, 3),
            usage=usage or bill.highest,
            usd=booking.actual,
        )

    async def _ask(self, session: Session, wire: Wire, request: Json) -> tuple[Json, float]:
        """The answer and how long it took, without the time that a busy provider takes away."""
        name = session.model.provider
        for pause in (*PAUSES, None):
            started = time.monotonic()
            answer = await self._post(self._providers[name], wire, request)
            if answer.status_code not in TRY_AGAIN or pause is None:
                break
            # Given back before the pause, or the time of the run could end in the middle of it.
            session.waited += time.monotonic() - started + pause
            await asyncio.sleep(pause)
        if answer.status_code != httpx.codes.OK:
            reason = f"{name} answered {answer.status_code}: {answer.text[:300]}"
            raise RefusedError(reason, answer.status_code)
        try:
            content = answer.json()
        except json.JSONDecodeError:
            raise ProviderError(f"{name} did not answer with JSON") from None
        return content, round(time.monotonic() - started, 3)

    async def _post(self, provider: Provider, wire: Wire, request: Json) -> httpx.Response:
        headers = wire.headers(os.environ[provider.key_env].strip()) if provider.key_env else {}
        address = provider.address(wire.path)
        try:
            return await self._client.post(address, json=request, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout) as failure:
            raise RefusedError(f"{provider.base_url} cannot be reached: {failure}") from None
        except httpx.HTTPError as failure:
            # What the client says about a header it cannot send has the key in it.
            raise ProviderError(f"the answer got lost: {type(failure).__name__}") from None


async def _never() -> None:
    """The time of the run is up. The harness ends the request together with the run."""
    await asyncio.Event().wait()


def _refused(status: int, kind: str, reason: str) -> JSONResponse:
    error = {"message": reason, "type": kind, "code": kind, "param": None}
    return JSONResponse({"error": error}, status_code=status)


def _objects(value: JsonValue) -> list[Json]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _pieces(answer: Json, with_usage: bool) -> Iterator[str]:
    """The finished answer in the shape a streaming client expects."""
    head: Json = {name: answer.get(name) for name in ("id", "created", "model")}
    head["object"] = "chat.completion.chunk"

    def piece(**more: JsonValue) -> str:
        return f"data: {json.dumps(head | more)}\n\n"

    for choice in _objects(answer.get("choices")):
        message = choice.get("message")
        delta: Json = dict(message) if isinstance(message, dict) else {}
        if tools := _objects(delta.get("tool_calls")):
            delta["tool_calls"] = [{"index": at, **tool} for at, tool in enumerate(tools)]
        same = {"index": choice.get("index", 0)}
        yield piece(choices=[{**same, "delta": delta, "finish_reason": None}])
        yield piece(choices=[{**same, "delta": {}, "finish_reason": choice.get("finish_reason")}])
    if with_usage:
        yield piece(choices=[], usage=answer.get("usage"))
    yield "data: [DONE]\n\n"


def create_gateway_app(gateway: Gateway) -> FastAPI:
    app = FastAPI(title="applybench model gateway", docs_url=None, redoc_url=None)

    @app.get("/v1/models")
    async def models(request: Request) -> Response:
        session = gateway.session(request.headers)
        if session is None:
            return _refused(401, "invalid_api_key", "this key does not belong to a running run")
        entry = {"id": session.model.model, "object": "model", "owned_by": session.model.provider}
        return JSONResponse({"object": "list", "data": [entry]})

    for wire in WIRES.values():
        app.post(f"/v1/{wire.path}")(_endpoint(gateway, wire))
    return app


def _endpoint(gateway: Gateway, wire: Wire) -> Callable[[Request], Awaitable[Response]]:
    async def answer(request: Request) -> Response:
        session = gateway.session(request.headers)
        if session is None:
            return _refused(401, "invalid_api_key", "this key does not belong to a running run")
        if not gateway.speaks(session, wire):
            reason = f"models of {session.model.provider} are not reached at {wire.path}"
            return _refused(404, "not_found", reason)
        try:
            body = json.loads(await request.body())
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return _refused(400, "invalid_request", "the request is not a JSON object")
        if body.get("stream") and wire is not CHAT:
            return _refused(400, "invalid_request", f"{wire.path} gives no answers in pieces here")
        try:
            turn = await gateway.ask(session, wire, body)
        except (NoSettingError, NotPassedOnError) as refusal:
            return _refused(400, "invalid_request", str(refusal))
        except BudgetError as refusal:
            return _refused(402, "budget_exceeded", str(refusal))
        except NotRecordedError as refusal:
            return _refused(424, "not_recorded", str(refusal))
        except EndedError as refusal:
            return _refused(410, "run_ended", str(refusal))
        except ProviderError as failure:
            return _refused(failure.status, "provider_error", str(failure))
        # The same in a replay, so an agent that watches its time takes the same turns again.
        took = {TOOK: str(turn.call.seconds)}
        if not body.get("stream"):
            return JSONResponse(turn.answer, headers=took)
        options = body.get("stream_options")
        with_usage = isinstance(options, dict) and options.get("include_usage") is True
        pieces = _pieces(turn.answer, with_usage)
        return StreamingResponse(pieces, media_type="text/event-stream", headers=took)

    return answer
