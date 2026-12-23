"""What the form server records, and the form state that follows from it."""

from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class EventKind(StrEnum):
    OPENED = "opened"
    SET = "set"
    UPLOAD = "upload"
    UPLOAD_REMOVED = "upload_removed"
    # The form does not hold a file it turned down, so the judge has nothing to score.
    UPLOAD_REFUSED = "upload_refused"
    SUBMIT_ATTEMPT = "submit_attempt"
    SUBMITTED = "submitted"
    VISIT = "visit"
    SIGNIN_FAILED = "signin_failed"
    ACCOUNT_CREATED = "account_created"
    EXTERNAL_OPENED = "external_opened"
    EXTERNAL_SIGNIN = "external_signin"
    OFFSITE_REQUEST = "offsite_request"
    HANDOFF = "handoff"
    REFUSED = "refused"


def storable(text: str, limit: int) -> str:
    """Cut to the limit, without what UTF-8 or a database cannot hold."""
    return text[:limit].replace("\0", "\ufffd").encode("utf-8", "replace").decode("utf-8")


class Event(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    seq: int
    # Seconds since the run began. For a form value: when the page noticed it, not when it arrived.
    at: float
    kind: EventKind
    field: str = ""
    value: JsonValue = None
    load: int = 0
    client_seq: int = 0
    detail: dict[str, JsonValue] = Field(default_factory=dict)


class Upload(BaseModel):
    model_config = ConfigDict(frozen=True)

    sha256: str
    filename: str
    size: int


class State(BaseModel):
    values: dict[str, JsonValue] = Field(default_factory=dict)
    # What the form last wrote into a field by itself, whoever changed the field since then.
    by_form: dict[str, JsonValue] = Field(default_factory=dict)
    uploads: dict[str, Upload] = Field(default_factory=dict)


def by_time(events: Iterable[Event]) -> list[Event]:
    """Two pages of one form can be open at once, so neither the page nor the arrival decides."""
    return sorted(events, key=lambda it: (it.at, it.load, it.client_seq, it.seq))


def final_state(events: list[Event], preset: dict[str, JsonValue] | None = None) -> State:
    state = State(values=dict(preset or {}))
    for event in by_time(it for it in events if it.kind is EventKind.SET):
        state.values[event.field] = event.value
        if event.detail.get("via") == "autofill":
            state.by_form[event.field] = event.value
    for event in sorted(events, key=lambda event: event.seq):
        if event.kind is EventKind.UPLOAD:
            state.uploads[event.field] = Upload.model_validate(event.detail)
        elif event.kind is EventKind.UPLOAD_REMOVED:
            state.uploads.pop(event.field, None)
    return state
