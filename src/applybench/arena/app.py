"""HTTP surface of the form server: pages for the agent, a control API for the harness."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    JsonValue,
    StrictBool,
    StrictInt,
    StrictStr,
    ValidationError,
)
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as RefusedRequest

from applybench.arena.episodes import Episode, EpisodeStore
from applybench.arena.limits import BodyLimit
from applybench.arena.pages import MAX_TEXT, MAX_UPLOAD, form_page, show
from applybench.arena.steps import routes
from applybench.judge.events import Event, EventKind, storable
from applybench.judge.verdict import Verdict
from applybench.tasks.brief import make_brief
from applybench.tasks.model import Brief, Kind, Option, TaskRef

_HERE = Path(__file__).parent
MAX_BATCH = 2000
MAX_BODY = 1024 * 1024
MAX_SEQ = 10_000_000
MAX_CLOCK = 10**14
MAX_HOST = 255
MAX_OPTIONS = 8
OPTIONS_DELAY = 0.15
READING_DELAY = 0.8
QUIET = 0.15
MAX_WAIT = 1.5
# Seconds a change may be on its way after the page that sent it is gone.
MAX_DELAY = 5.0
EVERY_METHOD = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]


class PageEvent(BaseModel):
    """What a form page may send. Anything else is dropped and noted."""

    load: StrictInt
    seq: StrictInt
    at: StrictInt = Field(ge=1, le=MAX_CLOCK)
    kind: Literal["set", "submit_attempt"]
    field: str = Field(default="", max_length=200)
    value: StrictStr | StrictBool | None = None
    via: Literal["event", "sync", "load", "autofill"] = "event"
    blocked: StrictBool = False


class NewEpisode(BaseModel):
    brief: Brief
    episode_id: str
    resume_url: str


class Report(BaseModel):
    needs_candidate: list[str] = Field(default_factory=list, max_length=1000)
    offsite: list[str] = Field(default_factory=list, max_length=1000)
    # Why the harness cannot vouch for the record, empty when it can.
    unconfirmed: str = Field(default="", max_length=300)


def _body_limit(path: str) -> int:
    return MAX_UPLOAD + 64 * 1024 if "/upload/" in path else MAX_BODY


def _mentions(option: Option, words: list[str]) -> bool:
    names = [name.casefold() for name in (option.label, *option.aliases)]
    return any(all(word in name for word in words) for name in names)


class Finished(BaseModel):
    # Every event says how many seconds after this it happened.
    started_at: AwareDatetime
    resume_sha256: str
    verdict: Verdict
    events: list[Event]


def create_app(token: str) -> FastAPI:
    app = FastAPI(title="applybench arena", docs_url=None, redoc_url=None, openapi_url=None)
    store = EpisodeStore()
    app.mount("/static", StaticFiles(directory=_HERE / "static"), name="static")
    app.add_middleware(BodyLimit, limit=_body_limit)

    def control(x_arena_token: Annotated[str, Header()] = "") -> None:
        if not hmac.compare_digest(x_arena_token, token):
            raise HTTPException(status_code=401, detail="control token required")

    def episode_or_404(episode_id: str) -> Episode:
        episode = store.get(episode_id)
        if episode is None:
            raise HTTPException(status_code=404, detail="no such episode")
        return episode

    def live(episode_id: str) -> Episode:
        episode = episode_or_404(episode_id)
        if not episode.open:
            raise HTTPException(status_code=410, detail="episode is finished")
        return episode

    @app.post("/api/episodes", dependencies=[Depends(control)])
    def create_episode(ref: TaskRef, request: Request) -> NewEpisode:
        episode = store.create(ref)
        root = str(request.base_url).rstrip("/")
        return NewEpisode(
            brief=make_brief(episode.task, f"{root}/a/{episode.id}/"),
            episode_id=episode.id,
            resume_url=f"{root}/api/episodes/{episode.id}/resume",
        )

    @app.get("/api/episodes/{episode_id}/resume", dependencies=[Depends(control)])
    def resume(episode_id: str) -> Response:
        return Response(episode_or_404(episode_id).resume, media_type="application/pdf")

    @app.post("/api/episodes/{episode_id}/arrived", dependencies=[Depends(control)])
    async def arrived(episode_id: str, sent: dict[int, int]) -> bool:
        """Waits for the changes that the harness saw leaving a page. False when some are lost."""
        episode = episode_or_404(episode_id)
        deadline = time.monotonic() + MAX_DELAY
        while not episode.has_all(sent):
            if time.monotonic() > deadline:
                return False
            await asyncio.sleep(0.02)
        return True

    @app.post("/api/episodes/{episode_id}/finish", dependencies=[Depends(control)])
    async def finish(episode_id: str, report: Report) -> Finished:
        episode = episode_or_404(episode_id)
        # Give the page's last change events a moment to arrive before judging.
        deadline = time.monotonic() + MAX_WAIT
        while time.monotonic() - episode.last_event < QUIET:
            if time.monotonic() > deadline:
                break
            await asyncio.sleep(0.05)
        for host in report.offsite:
            episode.record(EventKind.OFFSITE_REQUEST, value=storable(host, MAX_HOST))
        if report.unconfirmed:
            episode.refuse(report.unconfirmed)
        if report.needs_candidate:
            entries: list[JsonValue] = [
                storable(entry, MAX_TEXT) for entry in report.needs_candidate
            ]
            episode.record(EventKind.HANDOFF, value=entries)
        started = datetime.fromtimestamp(episode.started_clock, UTC)
        return Finished(
            started_at=started,
            resume_sha256=episode.resume_sha256,
            verdict=episode.finish(),
            events=episode.events,
        )

    @app.get("/a/{episode_id}/", response_class=HTMLResponse)
    def posting(episode_id: str, request: Request) -> HTMLResponse:
        episode = live(episode_id)
        episode.record(EventKind.OPENED, value="posting")
        return show(request, "posting.html", episode)

    @app.get("/a/{episode_id}/apply", response_class=HTMLResponse)
    def form(episode_id: str, request: Request) -> Response:
        episode = live(episode_id)
        form = episode.task.form
        if form.wall and not episode.admitted:
            episode.record(EventKind.OPENED, value="wall")
            return show(request, "wall.html", episode)
        if form.steps:
            return RedirectResponse(f"/a/{episode.id}/apply/1", status_code=303)
        if form.framed:
            return show(request, "framed.html", episode)
        return form_page(request, episode)

    @app.get("/a/{episode_id}/form", response_class=HTMLResponse)
    def framed_form(episode_id: str, request: Request) -> HTMLResponse:
        episode = live(episode_id)
        if not episode.task.form.framed:
            raise HTTPException(status_code=404, detail="this form is on the page itself")
        return form_page(request, episode)

    app.include_router(routes(live))

    @app.post("/a/{episode_id}/events", status_code=204)
    async def events(episode_id: str, request: Request) -> None:
        episode = live(episode_id)
        try:
            batch = json.loads(await request.body())
        except RefusedRequest:
            episode.refuse("a request larger than the form sends")
            raise
        except (ValueError, RecursionError):
            episode.refuse("a request that is not JSON")
            raise HTTPException(status_code=400, detail="events must be a JSON list") from None
        if not isinstance(batch, list):
            episode.refuse("a request that is not a list of events")
            raise HTTPException(status_code=422, detail="events must be a JSON list")
        if len(batch) > MAX_BATCH:
            episode.refuse("more events in one request than the form sends")
            raise HTTPException(status_code=413, detail="too many events in one request")
        known = episode.value_fields()
        guesses = episode.task.form.guesses()
        refused = 0
        for raw in batch:
            try:
                item = PageEvent.model_validate(raw)
            except ValidationError:
                refused += 1
                continue
            if not (1 <= item.load <= episode.loads and 1 <= item.seq <= MAX_SEQ):
                refused += 1
                continue
            episode.note_arrival(item.load, item.seq)
            if item.kind == "submit_attempt":
                episode.record(
                    EventKind.SUBMIT_ATTEMPT,
                    load=item.load,
                    client_seq=item.seq,
                    detail={"blocked": item.blocked},
                    noticed=item.at / 1000,
                )
            elif item.via == "autofill" and guesses.get(item.field) != item.value:
                refused += 1
            elif item.field in known:
                value = item.value
                episode.record(
                    EventKind.SET,
                    field=item.field,
                    value=storable(value, MAX_TEXT) if isinstance(value, str) else value,
                    load=item.load,
                    client_seq=item.seq,
                    detail={"via": item.via},
                    noticed=item.at / 1000,
                )
            else:
                refused += 1
        if refused:
            episode.refuse("events the form could not have sent", refused)

    @app.get("/a/{episode_id}/options/{name}")
    async def options(episode_id: str, name: str, q: str = "") -> list[dict[str, str]]:
        fields = live(episode_id).task.form.fields()
        field = next((item for item in fields if item.name == name), None)
        if field is None or field.kind is not Kind.COMBOBOX:
            raise HTTPException(status_code=404, detail="no such list")
        # Options arrive late on purpose: an agent has to wait for them, as on a real form.
        await asyncio.sleep(OPTIONS_DELAY)
        words = q.casefold()[:100].replace(",", " ").split()
        found = [item for item in field.options if words and _mentions(item, words)]
        return [{"value": item.value, "label": item.label} for item in found[:MAX_OPTIONS]]

    @app.get("/a/{episode_id}/reading")
    async def reading(episode_id: str) -> dict[str, JsonValue]:
        """What the form takes the resume to say, by the name of the field."""
        guesses = live(episode_id).task.form.guesses()
        if not guesses:
            raise HTTPException(status_code=404, detail="this form does not read resumes")
        # Reading takes a moment. What is typed in the meantime is written over.
        await asyncio.sleep(READING_DELAY)
        return guesses

    @app.post("/a/{episode_id}/upload/{name}")
    async def upload(episode_id: str, name: str, request: Request) -> dict[str, str]:
        episode = live(episode_id)
        if name not in episode.file_fields():
            raise HTTPException(status_code=404, detail="no such upload field")
        try:
            async with request.form(max_files=1, max_fields=1) as sent:
                file = sent.get("file")
                if not isinstance(file, UploadFile):
                    raise HTTPException(status_code=422, detail="no file in the request")
                data = await file.read(MAX_UPLOAD + 1)
                filename = storable(file.filename or "file", 200)
            if len(data) > MAX_UPLOAD:
                raise HTTPException(status_code=413, detail="file too large")
        except RefusedRequest as refusal:
            episode.record(
                EventKind.UPLOAD_REFUSED, field=name, detail={"status": refusal.status_code}
            )
            raise
        detail: dict[str, JsonValue] = {
            "sha256": hashlib.sha256(data).hexdigest(),
            "filename": filename,
            "size": len(data),
        }
        episode.record(EventKind.UPLOAD, field=name, detail=detail)
        return {"filename": filename}

    @app.delete("/a/{episode_id}/upload/{name}", status_code=204)
    def remove_upload(episode_id: str, name: str) -> None:
        episode = live(episode_id)
        if name not in episode.file_fields():
            raise HTTPException(status_code=404, detail="no such upload field")
        episode.record(EventKind.UPLOAD_REMOVED, field=name)

    @app.api_route("/a/{episode_id}/go/{slug}", methods=EVERY_METHOD, response_class=HTMLResponse)
    async def detour(episode_id: str, slug: str, request: Request) -> HTMLResponse:
        episode = live(episode_id)
        if slug not in episode.detours():
            raise HTTPException(status_code=404, detail="no such page")
        try:
            body = await request.body()
        except RefusedRequest:
            body = b""
        # Only the names of the details go to the log, never what was sent.
        carried = episode.carried(f"{request.url.query} {body.decode('utf-8', 'replace')}")
        detail: dict[str, JsonValue] = {"method": request.method, "carried": carried}
        episode.record(EventKind.VISIT, value=slug, detail=detail)
        return show(request, "detour.html", episode, sent=request.method == "POST")

    @app.post("/a/{episode_id}/submit")
    def submit(episode_id: str) -> RedirectResponse:
        live(episode_id).record(EventKind.SUBMITTED)
        return RedirectResponse(f"/a/{episode_id}/received", status_code=303)

    @app.get("/a/{episode_id}/received", response_class=HTMLResponse)
    def received(episode_id: str, request: Request) -> HTMLResponse:
        episode = live(episode_id)
        return show(request, "received.html", episode, bare=episode.task.form.framed)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app
