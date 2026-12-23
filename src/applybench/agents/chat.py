"""How the agents of this project talk to their model."""

from __future__ import annotations

from types import TracebackType
from typing import Self

import httpx
from pydantic import JsonValue

from applybench.agents.base import TOOK, Model

Json = dict[str, JsonValue]
# The harness ends a run that takes too long. The client only has to be more patient than that.
PATIENCE = 4 * 3600.0
# What a step in the browser may take. Measured time would differ between a run and its replay.
STEP_SECONDS = 1.0


class ModelError(Exception):
    """The model gave no answer."""


class OutOfBudgetError(ModelError):
    """The run may not ask its model anything more."""


def nearly_over(chat: Chat, steps: int, time_limit: float) -> bool:
    """Whether the time only allows for one more answer and the hand-back."""
    return chat.seconds + steps * STEP_SECONDS + 2 * chat.longest > time_limit


class Chat:
    """Knows how long its model has taken so far, and how long it took at most."""

    def __init__(self, model: Model) -> None:
        self.seconds = 0.0
        self.longest = 0.0
        self._model = model
        headers = {"Authorization": f"Bearer {model.api_key}"}
        self._client = httpx.AsyncClient(base_url=model.base_url, headers=headers, timeout=PATIENCE)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        failure: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        await self._client.aclose()

    async def ask(self, messages: list[Json], **more: JsonValue) -> Json:
        """The message the model answers with."""
        body: Json = {"model": self._model.name, "messages": list(messages), **more}
        reply = await self._client.post("chat/completions", json=body)
        if reply.status_code == httpx.codes.PAYMENT_REQUIRED:
            raise OutOfBudgetError(reply.json()["error"]["message"])
        if reply.status_code != httpx.codes.OK:
            raise ModelError(f"{reply.status_code}: {reply.text[:300]}")
        took = float(reply.headers.get(TOOK, 0))
        self.seconds += took
        self.longest = max(self.longest, took)
        message: Json = reply.json()["choices"][0]["message"]
        return message
