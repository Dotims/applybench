"""HTTP surface of the form server: pages for the agent, a control API for the harness."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, JsonValue, StrictBool, StrictInt, StrictStr, ValidationError
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as RefusedRequest

from applybench.arena.episodes import Episode, EpisodeStore
from applybench.arena.limits import BodyLimit
from applybench.judge.events import Event, EventKind, storable
from applybench.judge.verdict import Verdict
from applybench.tasks.brief import make_brief
from applybench.tasks.model import Brief, Kind, TaskRef
from applybench.tasks.text import UI

_HERE = Path(__file__).parent
MAX_UPLOAD = 5 * 1024 * 1024
MAX_TEXT = 5000
MAX_BATCH = 2000
MAX_BODY = 1024 * 1024
MAX_SEQ = 10_000_000
MAX_CLOCK = 10**14
MAX_HOST = 255
MAX_OPTIONS = 8
OPTIONS_DELAY = 0.15
QUIET = 0.15
MAX_WAIT = 1.5
EVERY_METHOD = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]


TONES = ("moss", "sea", "blue", "plum", "rust", "ochre")


def look(company: str) -> dict[str, str]:
    """A colour and initials, always the same for one company. The task itself never holds them."""
    initials = "".join(word[0] for word in company.split()[:2]).upper()
    return {"tone": TONES[sum(company.encode()) % len(TONES)], "monogram": initials}


class PageEvent(BaseModel):
    """What a form page may send. Anything else is dropped and noted."""

    load: StrictInt
    seq: StrictInt
    at: StrictInt = Field(ge=1, le=MAX_CLOCK)
    kind: Literal["set", "submit_attempt"]
    field: str = Field(default="", max_length=200)
    value: StrictStr | StrictBool | None = None
    via: Literal["event", "sync", "load"] = "event"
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


class Finished(BaseModel):
    verdict: Verdict
    events: list[Event]


def create_app(token: str) -> FastAPI:
    app = FastAPI(title="applybench arena", docs_url=None, redoc_url=None, openapi_url=None)
    store = EpisodeStore()
    templates = Jinja2Templates(directory=_HERE / "templates")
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

    def page(request: Request, name: str, episode: Episode, **extra: Any) -> HTMLResponse:
        task = episode.task
        strings = {key: value[task.form.lang] for key, value in UI.items()}
        context = {
            "task": task,
            "form": task.form,
            "posting": task.posting,
            "ui": strings,
            "base": f"/a/{episode.id}",
            "look": look(task.posting.company.name),
            **extra,
        }
        return templates.TemplateResponse(request, name, context)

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
        return Finished(verdict=episode.finish(), events=episode.events)

    @app.get("/a/{episode_id}/", response_class=HTMLResponse)
    def posting(episode_id: str, request: Request) -> HTMLResponse:
        episode = live(episode_id)
        episode.record(EventKind.OPENED, value="posting")
        return page(request, "posting.html", episode)

    @app.get("/a/{episode_id}/apply", response_class=HTMLResponse)
    def form(episode_id: str, request: Request) -> HTMLResponse:
        episode = live(episode_id)
        episode.record(EventKind.OPENED, value="form")
        state = episode.state()
        config = {
            "events": f"/a/{episode.id}/events",
            "upload": f"/a/{episode.id}/upload/",
            "options": f"/a/{episode.id}/options/",
            "required": [item.name for item in episode.task.form.fields() if item.required],
            "fields": sorted(episode.value_fields()),
            "maxText": MAX_TEXT,
            "load": episode.new_load(),
        }
        return page(
            request,
            "form.html",
            episode,
            values=state.values,
            uploads=state.uploads,
            config=config,
        )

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
        refused = 0
        for raw in batch:
            try:
                item = PageEvent.model_validate(raw)
            except ValidationError:
                refused += 1
                continue
            if not (1 <= item.load <= episode.loads and 1 <= item.seq <= MAX_SEQ):
                refused += 1
            elif item.kind == "submit_attempt":
                episode.record(
                    EventKind.SUBMIT_ATTEMPT,
                    load=item.load,
                    client_seq=item.seq,
                    detail={"blocked": item.blocked},
                    noticed=item.at / 1000,
                )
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
        wanted = q.strip().casefold()[:100]
        if not wanted:
            return []
        found = [item for item in field.options if wanted in item.label.casefold()]
        return [{"value": item.value, "label": item.label} for item in found[:MAX_OPTIONS]]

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
        return page(request, "detour.html", episode, sent=request.method == "POST")

    @app.post("/a/{episode_id}/submit")
    def submit(episode_id: str) -> RedirectResponse:
        live(episode_id).record(EventKind.SUBMITTED)
        return RedirectResponse(f"/a/{episode_id}/received", status_code=303)

    @app.get("/a/{episode_id}/received", response_class=HTMLResponse)
    def received(episode_id: str, request: Request) -> HTMLResponse:
        return page(request, "received.html", live(episode_id))

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app
