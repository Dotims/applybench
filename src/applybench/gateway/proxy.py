"""A chat completions endpoint in front of every model.

Agents of any origin get its address and a key that is good for one run. The endpoint picks the
model, books the worst case against the budget, and keeps every answer.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import secrets
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, NamedTuple

import httpx
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, JsonValue

from applybench.agents.base import TOOK
from applybench.gateway.budget import Budget, BudgetError, UnbilledError, most_tokens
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

Key = Annotated[str, Header()]

# Without a limit the cost of a call has no upper end.
LONGEST_ANSWER = 8192
# Nothing else travels on: a faster tier, a paid search or a second answer would cost extra.
PASSED_ON = frozenset(
    {
        "messages", "tools", "tool_choice", "parallel_tool_calls", "response_format",
        "temperature", "top_p", "seed", "stop", "reasoning_effort",
        "frequency_penalty", "presence_penalty",
    }
)  # fmt: skip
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
    # Why the budget of the run turned a request down.
    refused: str = ""
    # Why the run says nothing about the agent.
    trouble: str = ""
    cut_short: bool = False
    working: set[asyncio.Task[Turn]] = field(default_factory=set)

    def seconds(self) -> float:
        """The time the run has taken. An answer from the recording counts as long as it did."""
        shift = sum(call.seconds if call.replayed else -call.waited for call in self.calls)
        passed = time.monotonic() - self.started + shift
        return max(passed, self.time_limit) if self.cut_short else passed

    def add(self, turn: Turn) -> None:
        self.calls.append(turn.call)
        # The agent got over whatever had gone wrong before.
        self.trouble = ""
        if self.listener:
            self.listener(turn)


def _count(usage: Mapping[str, JsonValue], name: str, part: str = "") -> int:
    found = usage.get(name)
    if part:
        found = found.get(part) if isinstance(found, dict) else None
    return max(found, 0) if isinstance(found, int) else 0


def usage_of(answer: Mapping[str, JsonValue]) -> Usage | None:
    """Nothing when the provider did not say, which must not pass for a free call."""
    usage = answer.get("usage")
    if not isinstance(usage, dict) or "prompt_tokens" not in usage:
        return None
    read = _count(usage, "prompt_tokens")
    cached = min(read, _count(usage, "prompt_tokens_details", "cached_tokens"))
    written = _count(usage, "prompt_tokens_details", "cache_write_tokens")
    return Usage(
        input_tokens=read,
        cached_tokens=cached,
        cache_write_tokens=min(read - cached, written),
        # Reasoning that a provider leaves out of the parts still shows in the total.
        output_tokens=max(_count(usage, "completion_tokens"), _count(usage, "total_tokens") - read),
        reasoning_tokens=_count(usage, "completion_tokens_details", "reasoning_tokens"),
    )


def _longest(body: Json, allowed: int) -> int:
    """The longest answer the agent asked for, as far as the run allows it."""
    limits = [body.get(name) for name in ("max_completion_tokens", "max_tokens")]
    return min([allowed, *(limit for limit in limits if isinstance(limit, int) and limit > 0)])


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
        self._today = today or date.today()
        self._sessions: dict[str, Session] = {}

    def open(self, session: Session) -> str:
        key = f"run-{secrets.token_urlsafe(24)}"
        self._sessions[key] = session
        return key

    async def close(self, key: str) -> None:
        """Ends the run. An answer nobody waits for would keep a local model busy."""
        session = self._sessions.pop(key)
        for work in session.working:
            work.cancel()
        await asyncio.gather(*session.working, return_exceptions=True)

    def session(self, authorization: str) -> Session | None:
        return self._sessions.get(authorization.removeprefix("Bearer ").strip())

    async def chat(self, session: Session, body: Json) -> Turn:
        work = asyncio.create_task(self._chat(session, body))
        session.working.add(work)
        try:
            return await work
        except asyncio.CancelledError:
            if work.cancelled():
                raise EndedError("the run is over") from None
            raise
        finally:
            session.working.discard(work)

    async def _chat(self, session: Session, body: Json) -> Turn:
        """Answers from the recording or from the provider, whichever the mode asks for."""
        provider = self._providers[session.model.provider]
        longest = _longest(body, session.longest_answer)
        request: Json = {name: value for name, value in body.items() if name in PASSED_ON}
        request |= session.model.asks()
        request |= {"model": session.model.model, provider.limit: longest}
        highest = Usage(input_tokens=most_tokens(request), output_tokens=longest)
        worst = self._cost(session.model, highest)
        try:
            with session.budget.booked(worst) as booking:
                turn = await self._turn(session, request, highest, worst)
                booking.actual = turn.call.usd
        except BudgetError as refusal:
            session.refused = str(refusal)
            raise
        session.add(turn)
        if session.seconds() > session.time_limit:
            await _never()
        return turn

    async def _turn(self, session: Session, request: Json, highest: Usage, worst: Decimal) -> Turn:
        known = session.names.hide(request)
        place = self._place(session, known)
        recorded = self._recording.read(place) if self._recording and place else None
        if recorded and recorded.response is None:
            session.cut_short = True
            await _never()
        if recorded and recorded.response is not None:
            answer = session.names.show(recorded.response)
            usd = self._cost(session.model, recorded.usage)
            call = Call(started=time.time(), seconds=recorded.seconds, usage=recorded.usage,
                        usd=usd, replayed=True)  # fmt: skip
            return Turn(session.model.provider, call, request, answer)
        if self._mode is Mode.REPLAY:
            session.trouble = "the recording does not hold what this run asked"
            raise NotRecordedError(session.trouble)

        started = time.monotonic()
        try:
            answer, call = await self._live(session, request, highest, worst)
        except asyncio.CancelledError:
            if session.seconds() >= session.time_limit:
                self._keep(place, None, Usage(), time.monotonic() - started)
            raise
        self._keep(place, session.names.hide(answer), call.usage, call.seconds)
        return Turn(session.model.provider, call, request, answer)

    def _place(self, session: Session, known: Json) -> Path | None:
        before = session.asked.before(known)
        if self._recording is None or self._mode is Mode.LIVE:
            return None
        return self._recording.path(str(session.model), known, session.attempt, before)

    def _keep(self, place: Path | None, answer: Json | None, usage: Usage, seconds: float) -> None:
        if self._recording and place:
            recorded = Recorded(response=answer, usage=usage, seconds=round(seconds, 3))
            self._recording.write(place, recorded)

    def _cost(self, model: ModelRef, usage: Usage) -> Decimal:
        if not self._providers[model.provider].paid:
            return Decimal(0)
        return self._prices.cost(model.priced, usage, self._today)

    async def _live(
        self, session: Session, request: Json, highest: Usage, worst: Decimal
    ) -> tuple[Json, Call]:
        try:
            with self._budget.booked(worst) as booking:
                started = time.time()
                answer, seconds, waited = await self._ask(session.model.provider, request)
                usage = usage_of(answer) or highest
                booking.actual = self._cost(session.model, usage)
        except BudgetError as refusal:
            session.trouble = f"the budget of all runs: {refusal}"
            raise
        except ProviderError as failure:
            if failure.status in NOT_THE_AGENT:
                session.trouble = str(failure)
            raise
        return answer, Call(
            started=started, seconds=seconds, waited=waited, usage=usage, usd=booking.actual
        )

    async def _ask(self, name: str, request: Json) -> tuple[Json, float, float]:
        """The answer, how long it took, and the time before that lost to a busy provider."""
        began = time.monotonic()
        for pause in (*PAUSES, None):
            started = time.monotonic()
            answer = await self._post(self._providers[name], request)
            if answer.status_code not in TRY_AGAIN or pause is None:
                break
            await asyncio.sleep(pause)
        if answer.status_code != httpx.codes.OK:
            reason = f"{name} answered {answer.status_code}: {answer.text[:300]}"
            raise RefusedError(reason, answer.status_code)
        try:
            content = answer.json()
        except json.JSONDecodeError:
            raise ProviderError(f"{name} did not answer with JSON") from None
        return content, round(time.monotonic() - started, 3), round(started - began, 3)

    async def _post(self, provider: Provider, request: Json) -> httpx.Response:
        headers = {}
        if provider.key_env:
            headers["Authorization"] = f"Bearer {os.environ[provider.key_env]}"
        address = f"{provider.base_url}/chat/completions"
        try:
            return await self._client.post(address, json=request, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout) as failure:
            raise RefusedError(f"{provider.base_url} cannot be reached: {failure}") from None
        except httpx.HTTPError as failure:
            raise ProviderError(f"the answer got lost: {failure!r}") from None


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
    async def models(authorization: Key = "") -> Response:
        session = gateway.session(authorization)
        if session is None:
            return _refused(401, "invalid_api_key", "this key does not belong to a running run")
        entry = {"id": session.model.model, "object": "model", "owned_by": session.model.provider}
        return JSONResponse({"object": "list", "data": [entry]})

    @app.post("/v1/chat/completions")
    async def chat(request: Request, authorization: Key = "") -> Response:
        session = gateway.session(authorization)
        if session is None:
            return _refused(401, "invalid_api_key", "this key does not belong to a running run")
        try:
            body = json.loads(await request.body())
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return _refused(400, "invalid_request", "the request is not a JSON object")
        try:
            turn = await gateway.chat(session, body)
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

    return app
