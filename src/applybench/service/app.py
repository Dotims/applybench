"""HTTP surface of the results service."""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response, status
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.security import HTTPBearer
from prometheus_client import CONTENT_TYPE_LATEST
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.exc import TimeoutError as NoConnectionError

from applybench import __version__
from applybench.arena.limits import BodyLimit
from applybench.export import Board
from applybench.report import EpisodeResult
from applybench.service.contract import (
    Judged,
    Mistake,
    NewRun,
    Problem,
    RunDetail,
    RunId,
    RunState,
)
from applybench.service.database import behind
from applybench.service.metrics import Metrics, Watch
from applybench.service.store import ConflictError, Store, UnfitError, UnknownError

# The record of one form holds up to 50,000 events and 8 million characters.
MAX_BODY = 32 * 1024 * 1024
_REFUSALS = {UnknownError: 404, ConflictError: 409, UnfitError: 422, NoConnectionError: 503}


def create_app(store: Store, token: str) -> FastAPI:
    """Everybody can read. Whoever sends runs needs the token. Without one nobody can send any."""
    app = FastAPI(
        title="applybench results",
        version=__version__,
        summary="Keeps what runs recorded and ranks from its own verdicts.",
        responses={404: {"model": Problem}, 422: {"model": Problem}},
    )
    metrics = Metrics(store.engine)
    app.add_middleware(BodyLimit, limit=lambda _: MAX_BODY)
    app.add_middleware(Watch, metrics=metrics)

    def sender(request: Request) -> None:
        scheme, _, given = request.headers.get("Authorization", "").partition(" ")
        known = hmac.compare_digest(given.encode(), token.encode())
        if not token or not known or scheme.lower() != "bearer":
            detail = "the token is missing or wrong" if token else "this service takes no runs"
            headers = {"WWW-Authenticate": "Bearer"}
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers)

    def refuse(_: Request, refusal: Exception) -> JSONResponse:
        code = next(code for kind, code in _REFUSALS.items() if isinstance(refusal, kind))
        return JSONResponse({"detail": str(refusal)}, code)

    for kind in _REFUSALS:
        app.add_exception_handler(kind, refuse)
    # The first one only shows in the description of the API that a token is needed.
    senders_only = [Depends(HTTPBearer(auto_error=False)), Depends(sender)]

    @app.post("/runs", status_code=201, dependencies=senders_only)
    def open_run(new: NewRun, response: Response) -> RunState:
        """Announce a run. Sending the same one again answers 200 and changes nothing."""
        state, made = store.open(new)
        response.status_code = 201 if made else 200
        return state

    @app.post("/runs/{run_id}/forms", dependencies=senders_only)
    def add_form(run_id: RunId, result: EpisodeResult) -> Judged:
        """Send the result of one form. The verdict in it is kept as a claim and never ranked."""
        judged = store.add(run_id, result)
        metrics.forms.labels("yes" if judged.agreed else "no").inc()
        metrics.events.inc(len(result.events))
        return judged

    @app.post("/runs/{run_id}/close", dependencies=senders_only)
    def close_run(run_id: RunId) -> RunDetail:
        """Let the run into the rankings. All of its forms have to be here."""
        detail = store.close(run_id)
        metrics.runs.inc()
        return detail

    @app.get("/runs")
    def runs(
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
        after: RunId | None = None,
    ) -> list[RunState]:
        """The latest first. For the next page say the last run of this one in `after`."""
        return store.runs(limit, after)

    @app.get("/runs/{run_id}")
    def run(run_id: RunId) -> RunDetail:
        return store.detail(run_id)

    @app.get("/runs/{run_id}/forms")
    def forms(run_id: RunId) -> list[Judged]:
        return store.forms(run_id)

    @app.get("/forms/{number}")
    def form(number: Annotated[int, Path(ge=1, lt=2**63)], request: Request) -> EpisodeResult:
        """One form with everything that was recorded. A hidden one is shown to senders only."""
        result, secret = store.form(number)
        if secret:
            sender(request)
        return result

    @app.get("/boards")
    def boards() -> list[Board]:
        """The rankings, in the shape the static site is built from."""
        return store.boards()

    @app.get("/mistakes")
    def mistakes(
        suite: str = "smoke", agent: str = "", limit: Annotated[int, Query(ge=1, le=200)] = 20
    ) -> list[Mistake]:
        """The questions that contestants got wrong most often."""
        return store.mistakes(suite, agent, limit)

    @app.get("/health/live")
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", responses={503: {"model": Problem}})
    def ready() -> dict[str, str]:
        """Whether the database answers and has the tables this code needs."""
        try:
            trouble = behind(store.engine)
        except SQLAlchemyError as failure:
            trouble = f"the database does not answer: {type(failure).__name__}"
        if trouble:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, trouble)
        return {"status": "ok", "judge": store.judge}

    @app.get("/metrics", response_class=PlainTextResponse)
    def numbers() -> Response:
        return Response(metrics.text(), media_type=CONTENT_TYPE_LATEST)

    return app
