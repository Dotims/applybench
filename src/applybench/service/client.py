"""Sends finished runs to a results service and brings them back as directories."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
from pydantic import TypeAdapter, ValidationError

from applybench.bundle import Bundle, Job
from applybench.report import EpisodeResult, Plan, RunSummary
from applybench.service.contract import Judged, NewRun, RunDetail, RunState
from applybench.tasks.model import TaskRef

# Judging a long record takes the service a while.
PATIENCE = 60.0
_TASK = re.compile(r"([a-z]+)-([a-z]+)-(\w+)")


class RefusedError(RuntimeError):
    """The service did not take or give what it was asked for."""


def service(address: str, token: str = "") -> httpx.Client:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.Client(base_url=address, headers=headers, timeout=PATIENCE)


def _asked[Answer](
    client: httpx.Client, kind: type[Answer], method: str, path: str, body: str | None = None
) -> Answer:
    headers = {"Content-Type": "application/json"} if body is not None else {}
    try:
        answer = client.request(method, path, content=body, headers=headers)
    except httpx.HTTPError as failure:
        reason = str(failure) or type(failure).__name__
        raise RefusedError(f"{client.base_url} does not answer: {reason}") from None
    if answer.is_error:
        try:
            detail = answer.json()["detail"]
        except (ValueError, KeyError, TypeError):
            detail = answer.text[:300]
        raise RefusedError(f"{method} {path}: {answer.status_code}, {detail}")
    try:
        return TypeAdapter(kind).validate_json(answer.content)
    except ValidationError:
        raise RefusedError(f"{method} {path}: this is no answer of a results service") from None


def send(
    client: httpx.Client, run: Path, on_form: Callable[[EpisodeResult, Judged], None] | None = None
) -> RunDetail:
    """Sends everything in the directory of a finished run. Can be repeated after a failure."""
    summary = RunSummary.model_validate_json((run / "summary.json").read_text())
    plan = Plan.model_validate(summary.model_dump(include=set(Plan.model_fields)))
    new = NewRun(plan=plan, started_at=summary.started_at, paid_usd=summary.paid_usd)
    state = _asked(client, RunState, "POST", "/runs", new.model_dump_json())
    place = f"/runs/{state.id}"
    for result in Bundle(run).results():
        judged = _asked(client, Judged, "POST", f"{place}/forms", result.model_dump_json())
        if on_form:
            on_form(result, judged)
    return _asked(client, RunDetail, "POST", f"{place}/close")


def closed(client: httpx.Client, at_once: int = 100) -> Iterator[RunState]:
    """All runs that are complete, asked for page by page."""
    wanted = f"/runs?limit={at_once}"
    page = _asked(client, list[RunState], "GET", wanted)
    while page:
        yield from (state for state in page if state.closed_at)
        page = _asked(client, list[RunState], "GET", f"{wanted}&after={page[-1].id}")


def _place(result: EpisodeResult) -> Job:
    """The name of a hidden task says a number in place of the seed."""
    named = _TASK.fullmatch(result.task_id)
    if named is None:
        raise RefusedError(f"the service names a task {result.task_id!r}")
    family, lang, number = named.groups()
    seed, alias = (int(number), "") if number.isdecimal() else (0, number)
    ref = TaskRef.model_validate({"family": family, "lang": lang, "seed": seed, "alias": alias})
    return Job(result.agent, ref, result.attempt)


def fetch(client: httpx.Client, run_id: str, out: Path) -> Path:
    """Writes a run into a folder of `out` that looks like the one it was sent from, with the
    verdicts and the numbers of the service. Traces and pictures stay where the run was made."""
    detail = _asked(client, RunDetail, "GET", f"/runs/{run_id}")
    if detail.id != run_id:
        raise RefusedError(f"asked for run {run_id}, the service answered with {detail.id}")
    if detail.summary is None:
        raise RefusedError(f"run {run_id} is not closed, or is waiting for this judge")
    place = out / detail.id
    bundle = Bundle(place)
    with bundle.alone():
        bundle.begin(detail.plan, [], resume=False)
        for judged in _asked(client, list[Judged], "GET", f"/runs/{run_id}/forms"):
            result = _asked(client, EpisodeResult, "GET", f"/forms/{judged.id}")
            bundle.keep(_place(result), result)
        bundle.finish(detail.summary)
    return place
