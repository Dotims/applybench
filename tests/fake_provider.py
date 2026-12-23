"""A provider of models that answers from a script and remembers what it was asked."""

from __future__ import annotations

import asyncio
import inspect
import time
from collections.abc import Awaitable, Callable
from datetime import date

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import JsonValue

from applybench.gateway.budget import Budget
from applybench.gateway.prices import price_table
from applybench.gateway.providers import Provider
from applybench.gateway.proxy import Gateway
from applybench.gateway.recording import Json, Mode, Recording

DAY = date(2026, 12, 23)
NATIVE = {"anthropic": "messages", "openai": "responses", "google": "interactions"}


def providers(origin: str = "http://fake") -> dict[str, Provider]:
    """The providers that have a key, as if all of them lived at this address."""
    limits = {"openai": "max_completion_tokens"}
    return {
        name: Provider(
            base_url=f"{origin}/v1", key_env="FAKE_KEY", native=native,
            limit=limits.get(name, "max_tokens"),
        )
        for name, native in NATIVE.items()
    }  # fmt: skip


PROVIDERS = {"ollama": Provider(base_url="http://fake/v1"), **providers()}


def answer(text: str = "hello", read: int = 1000, wrote: int = 100, **more: JsonValue) -> Json:
    said: Json = {"role": "assistant", "content": text, **more}
    return {
        "id": "x",
        "object": "chat.completion",
        "created": 1,
        "model": "fake",
        "choices": [{"index": 0, "message": said, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": read,
            "completion_tokens": wrote,
            "total_tokens": read + wrote,
        },
    }


Reply = Callable[[Json], Json | int | Awaitable[Json]]
# Vendors put the key into different headers.
KEYS = ("authorization", "x-api-key", "x-goog-api-key")


class FakeProvider:
    """`reply` gets the request and gives the answer, or a status code for a refusal."""

    def __init__(self, reply: Reply | None = None, thinks: float = 0.0) -> None:
        self.thinks = thinks
        self.origin = ""
        self.abandoned = 0
        self.asked: list[Json] = []
        self.keys: list[str] = []
        self.reply = reply or (lambda _: answer(f"answer {len(self.asked)}"))
        self.app = FastAPI()
        for path in ("chat/completions", *NATIVE.values()):
            self.app.post(f"/v1/{path}")(self._answer)

    async def _answer(self, request: Request) -> Response:
        body = await request.json()
        self.asked.append(body)
        self.keys.append("".join(request.headers.get(name, "") for name in KEYS))
        if not await self._think(request):
            self.abandoned += 1
            return Response(status_code=499)
        said = self.reply(body)
        if inspect.isawaitable(said):
            said = await said
        if isinstance(said, int):
            return Response("no", status_code=said)
        return JSONResponse(said)

    async def _think(self, request: Request) -> bool:
        """False when the client hung up before the answer was ready."""
        ready = time.monotonic() + self.thinks
        while time.monotonic() < ready:
            if await request.is_disconnected():
                return False
            await asyncio.sleep(0.02)
        return True

    def gateway(
        self,
        mode: Mode = Mode.LIVE,
        recording: Recording | None = None,
        budget: Budget | None = None,
    ) -> Gateway:
        return Gateway(
            httpx.AsyncClient(transport=httpx.ASGITransport(self.app)),
            price_table(),
            budget=budget,
            mode=mode,
            recording=recording,
            providers=PROVIDERS,
            today=DAY,
        )
