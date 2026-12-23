"""Answers of models, kept on disk, so that a run can be repeated without a single call."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, JsonValue

from applybench.gateway.prices import Usage

Json = dict[str, JsonValue]


class Mode(StrEnum):
    """`live` calls every time, `record` calls when there is no recording, `replay` never calls."""

    LIVE = "live"
    RECORD = "record"
    REPLAY = "replay"


class NotRecordedError(Exception):
    """A replay asked for something the recorded run never asked."""


class Recorded(BaseModel):
    """`response` is missing when the time of the run was up before the answer came."""

    response: Json | None
    usage: Usage
    seconds: float
    # The limit of that run. A run with more time than that has to ask again.
    time_limit: float | None = None

    def ends(self, time_limit: float) -> bool:
        """Whether a run with this limit is over before the answer comes."""
        return self.response is None and (self.time_limit is None or time_limit <= self.time_limit)


class Names:
    """Swaps what differs from run to run, such as a port, for names that stay the same.

    `stands_for` maps each name to the text of this run. Neither side needs escaping in JSON.
    """

    def __init__(self, stands_for: Mapping[str, str]) -> None:
        # Longest first: one name can be the start of another.
        self._pairs = sorted(stands_for.items(), key=lambda pair: -len(pair[1]))

    @staticmethod
    def _swap(value: Json, pairs: list[tuple[str, str]]) -> Json:
        text = json.dumps(value, ensure_ascii=False)
        for old, new in pairs:
            text = text.replace(old, new)
        swapped: Json = json.loads(text)
        return swapped

    def hide(self, value: Json) -> Json:
        return self._swap(value, [(actual, name) for name, actual in self._pairs])

    def show(self, value: Json) -> Json:
        return self._swap(value, self._pairs)


class Recording:
    """Finds an answer by the model, the request, the attempt and how often it was asked before.

    The last two keep repeated attempts independent: five attempts are five answers, also when the
    question is the same every time.
    """

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def path(self, model: str, request: Json, attempt: int, asked_before: int) -> Path:
        named: list[JsonValue] = [model, request, attempt, asked_before]
        text = json.dumps(named, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        digest = hashlib.sha256(text.encode()).hexdigest()
        return self._folder / digest[:2] / f"{digest}.json"

    def read(self, path: Path) -> Recorded | None:
        return Recorded.model_validate_json(path.read_text()) if path.exists() else None

    def write(self, path: Path, recorded: Recorded) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        # A run that is stopped while writing must not leave half an answer behind.
        draft = path.with_suffix(".part")
        draft.write_text(recorded.model_dump_json(indent=2))
        draft.replace(path)


class Asked:
    """Counts equal requests within one run."""

    def __init__(self) -> None:
        self._seen: Counter[str] = Counter()

    def before(self, request: Json) -> int:
        text = json.dumps(request, sort_keys=True)
        self._seen[text] += 1
        return self._seen[text] - 1
