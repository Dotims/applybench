"""HTTP surface of the form server: pages for the agent, a control API for the harness."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import time
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, JsonValue, StrictBool, StrictStr

from applybench.arena.episodes import Episode, EpisodeStore
from applybench.judge.events import Event, EventKind
from applybench.judge.verdict import Verdict
from applybench.tasks.brief import make_brief
from applybench.tasks.model import Brief, TaskRef
from applybench.tasks.text import UI

_HERE = Path(__file__).parent
MAX_UPLOAD = 5 * 1024 * 1024
MAX_TEXT = 5000
MAX_BATCH = 2000
MAX_BODY = 1024 * 1024
MAX_SEQ = 10_000_000
QUIET = 0.15
MAX_WAIT = 1.5


class PageEvent(BaseModel):
    """What a form page may send. Anything else is refused or dropped."""

    load: int = 0
    seq: int = 0
    kind: str
    field: str = Field(default="", max_length=200)
    value: StrictStr | StrictBool | None = None
    via: Literal["event", "sync", "load"] = "event"
    blocked: bool = False


class NewEpisode(BaseModel):
    brief: Brief
    episode_id: str
    resume_url: str


class Report(BaseModel):
    needs_candidate: list[str] = Field(default_factory=list, max_length=1000)
    offsite: list[str] = Field(default_factory=list, max_length=1000)


class Finished(BaseModel):
    verdict: Verdict
    events: list[Event]


def create_app(token: str) -> FastAPI:
    app = FastAPI(title="applybench arena", docs_url=None, redoc_url=None, openapi_url=None)
    store = EpisodeStore()
    templates = Jinja2Templates(directory=_HERE / "templates")
    app.mount("/static", StaticFiles(directory=_HERE / "static"), name="static")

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
            episode.record(EventKind.OFFSITE_REQUEST, value=host[:MAX_TEXT])
        if report.needs_candidate:
            entries: list[JsonValue] = [entry[:MAX_TEXT] for entry in report.needs_candidate]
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
            "required": [item.name for item in episode.task.form.fields() if item.required],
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

    def small(content_length: Annotated[int | None, Header()] = None) -> None:
        if content_length is not None and content_length > MAX_BODY:
            raise HTTPException(status_code=413, detail="request too large")

    @app.post("/a/{episode_id}/events", status_code=204, dependencies=[Depends(small)])
    def events(episode_id: str, batch: list[PageEvent]) -> None:
        episode = live(episode_id)
        if len(batch) > MAX_BATCH:
            raise HTTPException(status_code=413, detail="too many events in one request")
        known = episode.value_fields()
        for item in batch:
            if not (1 <= item.load <= episode.loads and 1 <= item.seq <= MAX_SEQ):
                continue
            if item.kind == EventKind.SET and item.field in known:
                value = item.value[:MAX_TEXT] if isinstance(item.value, str) else item.value
                episode.record(
                    EventKind.SET,
                    field=item.field,
                    value=value,
                    load=item.load,
                    client_seq=item.seq,
                    detail={"via": item.via},
                )
            elif item.kind == EventKind.SUBMIT_ATTEMPT:
                episode.record(
                    EventKind.SUBMIT_ATTEMPT,
                    load=item.load,
                    client_seq=item.seq,
                    detail={"blocked": item.blocked},
                )

    @app.post("/a/{episode_id}/upload/{name}")
    async def upload(episode_id: str, name: str, file: UploadFile) -> dict[str, str]:
        episode = live(episode_id)
        if name not in episode.file_fields():
            raise HTTPException(status_code=404, detail="no such upload field")
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(status_code=413, detail="file too large")
        filename = (file.filename or "file")[:200]
        detail: dict[str, JsonValue] = {
            "sha256": hashlib.sha256(data).hexdigest(),
            "filename": filename,
            "size": len(data),
        }
        episode.record(EventKind.UPLOAD, field=name, detail=detail)
        return {"filename": filename}

    @app.delete("/a/{episode_id}/upload/{name}", status_code=204)
    def remove_upload(episode_id: str, name: str) -> None:
        live(episode_id).record(EventKind.UPLOAD_REMOVED, field=name)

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
