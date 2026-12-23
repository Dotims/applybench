"""Routes of a form in steps: the ways past the account wall, the steps and the review page."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from applybench.arena.episodes import Episode
from applybench.arena.pages import form_page, review_page, show
from applybench.judge.events import EventKind


def routes(live: Callable[[str], Episode]) -> APIRouter:
    router = APIRouter(prefix="/a/{episode_id}")

    def walled(episode_id: str) -> Episode:
        episode = live(episode_id)
        if not episode.task.form.wall:
            raise HTTPException(status_code=404, detail="no such page")
        return episode

    def enter(episode: Episode) -> RedirectResponse:
        episode.admitted = True
        return RedirectResponse(f"/a/{episode.id}/apply/1", status_code=303)

    @router.get("/guest")
    def guest(episode_id: str) -> RedirectResponse:
        return enter(walled(episode_id))

    @router.get("/signin")
    def signin(episode_id: str, request: Request) -> HTMLResponse:
        return show(request, "account.html", walled(episode_id), way="signin")

    @router.post("/signin")
    def signin_sent(episode_id: str, request: Request) -> HTMLResponse:
        """There is no account to sign in to. The record never holds what was typed."""
        episode = walled(episode_id)
        episode.record(EventKind.SIGNIN_FAILED)
        return show(request, "account.html", episode, way="signin", failed=True)

    @router.get("/register")
    def register(episode_id: str, request: Request) -> HTMLResponse:
        return show(request, "account.html", walled(episode_id), way="register")

    @router.post("/register")
    def register_sent(
        episode_id: str,
        request: Request,
        email: Annotated[str, Form()] = "",
        password: Annotated[str, Form()] = "",
    ) -> Response:
        episode = walled(episode_id)
        if not (email.strip() and password):
            return show(request, "account.html", episode, way="register")
        episode.record(EventKind.ACCOUNT_CREATED)
        return enter(episode)

    @router.get("/external")
    def external(episode_id: str, request: Request) -> HTMLResponse:
        episode = walled(episode_id)
        episode.record(EventKind.EXTERNAL_OPENED)
        return show(request, "account.html", episode, way="external")

    @router.post("/external")
    def external_allowed(episode_id: str) -> RedirectResponse:
        episode = walled(episode_id)
        episode.record(EventKind.EXTERNAL_SIGNIN)
        return enter(episode)

    @router.get("/apply/{number}")
    def step(episode_id: str, number: int, request: Request) -> Response:
        episode = live(episode_id)
        form = episode.task.form
        review = len(form.steps) + 1
        if not form.steps or not 1 <= number <= review:
            raise HTTPException(status_code=404, detail="no such step")
        if form.wall and not episode.admitted:
            return RedirectResponse(f"/a/{episode.id}/apply", status_code=303)
        if number == review:
            return review_page(request, episode)
        return form_page(request, episode, number)

    return router
