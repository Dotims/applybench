"""The commands around the results service. None of them needs a browser."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer
import uvicorn
from rich.console import Console

from applybench.bundle import OtherRunError
from applybench.report import EpisodeResult
from applybench.service import client as remote
from applybench.service.contract import Judged

if TYPE_CHECKING:
    from sqlalchemy import Engine

app = typer.Typer(
    help="Keep runs in PostgreSQL and rank from them.", no_args_is_help=True, add_completion=False
)
console = Console()

Database = Annotated[
    str,
    typer.Option(
        envvar="APPLYBENCH_DATABASE_URL",
        show_envvar=True,
        help="Address of the PostgreSQL database.",
    ),
]
Salt = Annotated[
    Path | None,
    typer.Option(
        "--salt-file",
        envvar="APPLYBENCH_SALT_FILE",
        exists=True,
        dir_okay=False,
        help="The secret behind the hidden suite. Without it no hidden run is taken.",
    ),
]
Token = Annotated[
    str,
    typer.Option(
        envvar="APPLYBENCH_SERVICE_TOKEN",
        show_envvar=True,
        help="Whoever sends runs has to know it. A service without one only shows.",
    ),
]


def _engine(database: str) -> Engine:
    try:
        from applybench.service.database import connect
    except ModuleNotFoundError as missing:
        why = f"the service needs {missing.name}: install applybench with the extra 'service'"
        raise typer.BadParameter(why) from None
    from sqlalchemy.exc import ArgumentError

    try:
        return connect(database)
    except ArgumentError:
        # The message of the library would show the password.
        raise typer.BadParameter("this is no address of a database") from None


def _salt(file: Path | None) -> str:
    return file.read_text().strip() if file else ""


def _tell(agent: str, task_id: str, attempt: int, ready: bool) -> None:
    verdict = "ready for review" if ready else "not ready"
    line = f"{agent} {task_id} attempt {attempt}: another verdict here, {verdict}"
    console.print(line, soft_wrap=True, markup=False)


@app.command()
def prepare(database: Database, salt_file: Salt = None) -> None:
    """Bring the tables up to date and judge what this version has not judged yet.

    Run it before `start` after every update. Services of the old version can go on meanwhile.
    """
    engine = _engine(database)
    from applybench.rerun import same
    from applybench.service.database import migrate
    from applybench.service.store import Store

    migrate(engine)
    store = Store(engine, _salt(salt_file))
    judged = changed = 0
    for review in store.catch_up():
        judged += 1
        if not same(review.before, review.after):
            changed += 1
            _tell(review.agent, review.task_id, review.attempt, review.after.ready)
    console.print(f"Judge {store.judge}: {judged} forms judged again, {changed} came out changed.")


@app.command()
def start(
    database: Database,
    token: Token = "",
    salt_file: Salt = None,
    host: Annotated[str, typer.Option(help="Address to listen on.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(min=1, max=65535)] = 19400,
) -> None:
    """Serve the rankings and take new runs."""
    engine = _engine(database)
    from sqlalchemy.exc import OperationalError

    from applybench.service.app import create_app
    from applybench.service.database import behind
    from applybench.service.store import Store

    try:
        trouble = behind(engine)
    except OperationalError as failure:
        trouble = f"the database does not answer: {failure.orig}".strip()
    if trouble:
        raise typer.BadParameter(f"{trouble}. `applybench service prepare` brings it up to date.")
    uvicorn.run(create_app(Store(engine, _salt(salt_file)), token), host=host, port=port)


@app.command()
def submit(
    runs: Annotated[list[Path], typer.Argument(help="Directories written by `applybench run`.")],
    to: Annotated[str, typer.Option(help="Address of a results service.")],
    token: Token = "",
) -> None:
    """Send finished runs to a service, which judges every form again.

    Ends with an error when the service came to another verdict on one of them.
    """
    disputed = 0

    def note(_: EpisodeResult, judged: Judged) -> None:
        nonlocal disputed
        if not judged.agreed:
            disputed += 1
            _tell(judged.agent, judged.task_id, judged.attempt, judged.ready)

    with remote.service(to, token) as client:
        for run in runs:
            if not (run / "summary.json").exists():
                raise typer.BadParameter(f"{run} has no summary.json, so it is no finished run")
            try:
                detail = remote.send(client, run, note)
            except remote.RefusedError as refusal:
                raise typer.BadParameter(str(refusal)) from None
            console.print(f"{run}: run {detail.id}, {detail.received} forms", soft_wrap=True)
    if disputed:
        console.print(
            f"{disputed} forms were judged otherwise. The service ranks its own verdicts."
        )
        raise typer.Exit(1)


@app.command()
def fetch(
    source: Annotated[str, typer.Argument(metavar="ADDRESS", help="Of a results service.")],
    out: Annotated[Path, typer.Option(help="Every run gets a directory in here.")],
    only: Annotated[str, typer.Option(help="Comma-separated runs. All when left out.")] = "",
    token: Token = "",
) -> None:
    """Bring runs back as directories, for `applybench export`, `report` and `compare`."""
    named = [name.strip() for name in only.split(",") if name.strip()]
    with remote.service(source, token) as client:
        try:
            for run_id in named or [state.id for state in remote.closed(client)]:
                console.print(str(remote.fetch(client, run_id, out)), soft_wrap=True)
        except (remote.RefusedError, OtherRunError) as refusal:
            raise typer.BadParameter(str(refusal)) from None
