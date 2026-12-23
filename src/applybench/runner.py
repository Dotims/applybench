"""Runs agents against tasks: starts the form server, drives a browser, collects verdicts."""

from __future__ import annotations

import asyncio
import os
import platform
import secrets
import socket
import tempfile
import time
from collections import deque
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import httpx
import uvicorn
from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Request,
    Route,
    WebSocketRoute,
    async_playwright,
)
from playwright.async_api import Error as BrowserError

from applybench.agents.base import Agent, Context, Handback
from applybench.arena.app import MAX_HOST, Finished, NewEpisode, Report, create_app
from applybench.judge.events import Event, EventKind, storable
from applybench.judge.verdict import judge
from applybench.netguard import Sinkhole, browser_args, inside, site
from applybench.report import Environment, EpisodeResult, RunSummary, summarise
from applybench.tasks.families import build_task
from applybench.tasks.model import TaskRef

PORTS = range(19100, 19200)
EPISODE_TIMEOUT = 180.0


AgentFactory = Callable[[], Agent]
FLUSH_TIMEOUT = 5.0
_REPORT = "window.dispatchEvent(new Event('arena:sync'))"
CLOSE_TIMEOUT = 15.0
MAX_ENTRIES = 100
MAX_ENTRY = 1000
MAX_HOSTS = 200


def listen() -> socket.socket:
    """A listening socket on the first free port. Held from here on, so nobody can take it."""
    for port in PORTS:
        held = socket.socket()
        held.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            held.bind(("127.0.0.1", port))
            held.listen()
        except OSError:
            held.close()
            continue
        held.setblocking(False)
        return held
    raise RuntimeError(f"no free port in {PORTS.start}-{PORTS.stop - 1}")


@asynccontextmanager
async def arena(token: str) -> AsyncIterator[str]:
    held = listen()
    port = held.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(token), log_level="warning"))
    serving = asyncio.create_task(server.serve(sockets=[held]))
    while not server.started:
        if serving.done():
            await serving
        await asyncio.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await serving


class Traffic:
    """Counts requests in flight, so the browser is not closed over an unsent change."""

    def __init__(self, context: BrowserContext) -> None:
        self._pending: set[Request] = set()
        context.on("request", self._pending.add)
        context.on("requestfinished", self._pending.discard)
        context.on("requestfailed", self._pending.discard)

    async def settle(self, quiet: float = 0.3, limit: float = 5.0) -> bool:
        """True once nothing was in flight for `quiet` seconds, false when the time ran out."""
        deadline = time.monotonic() + limit
        calm_since = time.monotonic()
        while time.monotonic() < deadline:
            if self._pending:
                calm_since = time.monotonic()
            elif time.monotonic() - calm_since >= quiet:
                return True
            await asyncio.sleep(0.02)
        return False


async def _answers(page: Page) -> bool:
    """Ask one page to report what its form holds. A closed page has nothing left to say."""
    for _ in range(2):
        if page.is_closed():
            return True
        try:
            await asyncio.wait_for(page.evaluate(_REPORT), FLUSH_TIMEOUT)
        except TimeoutError:
            return False
        except BrowserError:
            # A page in the middle of a navigation fails once and answers a moment later.
            await asyncio.sleep(0.2)
        else:
            return True
    return page.is_closed()


async def _flush(context: BrowserContext, traffic: Traffic) -> bool:
    """False when a page did not answer or its report may not have reached the server."""
    answers = [await _answers(page) for page in context.pages]
    arrived = await traffic.settle()
    return all(answers) and arrived


def unjudged(ref: TaskRef, reason: str) -> Finished:
    """The result of a run the form server could not judge: nothing counts, the record is open."""
    hole = Event(seq=1, at=0.0, kind=EventKind.REFUSED, value=1, detail={"reason": reason})
    return Finished(verdict=judge(build_task(ref), [hole], {}), events=[hole])


async def run_episode(
    browser: Browser,
    control: httpx.AsyncClient,
    origin: str,
    sinkhole: Sinkhole,
    agent_name: str,
    agent: Agent,
    ref: TaskRef,
    attempt: int,
    workdir: Path,
) -> EpisodeResult:
    created = await control.post("/api/episodes", json=ref.model_dump())
    created.raise_for_status()
    episode = NewEpisode.model_validate(created.json())
    resume_path = workdir / episode.episode_id / episode.brief.resume_filename
    resume_path.parent.mkdir(parents=True)
    resume_path.write_bytes((await control.get(episode.resume_url)).content)

    offsite: set[str] = set()
    sinkhole.drain()

    async def guard(route: Route) -> None:
        if inside(route.request.url, origin):
            await route.continue_()
        else:
            offsite.add(site(route.request.url))
            await route.abort()

    async def no_sockets(socket: WebSocketRoute) -> None:
        offsite.add(site(socket.url))
        await socket.close()

    locale = "pl-PL" if ref.lang == "pl" else "en-GB"
    context = await browser.new_context(locale=locale, service_workers="block")
    await context.route("**/*", guard)
    await context.route_web_socket("**/*", no_sockets)
    traffic = Traffic(context)
    page = await context.new_page()
    handback, error = Handback(), ""
    started = time.monotonic()
    try:
        key = build_task(ref) if agent.sees_answer_key else None
        run = agent.run(Context(episode.brief, page, resume_path, key))
        handback = await asyncio.wait_for(run, EPISODE_TIMEOUT)
    except Exception as failure:
        error = storable(f"{type(failure).__name__}: {failure}".splitlines()[0], 300)
    seconds = time.monotonic() - started
    confirmed = await _flush(context, traffic)
    with suppress(TimeoutError):
        await asyncio.wait_for(context.close(), CLOSE_TIMEOUT)
    offsite |= sinkhole.drain()
    if not confirmed:
        error = error or "the form page did not answer the final check"

    # An agent may hand back anything: only what the judge would read goes to the server.
    entries = [storable(str(entry), MAX_ENTRY) for entry in handback.needs_candidate[:MAX_ENTRIES]]
    report = Report(
        needs_candidate=entries,
        offsite=sorted(storable(host, MAX_HOST) for host in offsite)[:MAX_HOSTS],
        unconfirmed=not confirmed,
    )
    try:
        finished = await control.post(
            f"/api/episodes/{episode.episode_id}/finish", json=report.model_dump()
        )
        finished.raise_for_status()
        outcome = Finished.model_validate(finished.json())
    except (httpx.HTTPError, ValueError) as failure:
        # One run without a verdict must not end the whole suite.
        error = error or storable(f"the form server could not judge the run: {failure}", 300)
        outcome = unjudged(ref, "the form server could not judge the run")
    return EpisodeResult(
        agent=agent_name,
        task_id=ref.id,
        attempt=attempt,
        seconds=round(seconds, 2),
        error=error,
        verdict=outcome.verdict,
        events=outcome.events,
    )


def _processor() -> str:
    info = Path("/proc/cpuinfo")
    lines = info.read_text().splitlines() if info.exists() else []
    named = (line.split(":", 1)[1].strip() for line in lines if line.startswith("model name"))
    return next(named, platform.processor() or platform.machine())


def _fresh(episodes_dir: Path) -> Path:
    """Episodes of an earlier run in the same place would mix with the new ones."""
    episodes_dir.mkdir(parents=True, exist_ok=True)
    for old in episodes_dir.glob("*__*__*.json"):
        old.unlink()
    return episodes_dir


async def run_suite(
    suite_name: str,
    refs: list[TaskRef],
    agents: Mapping[str, AgentFactory],
    out: Path,
    repeats: int = 1,
    on_result: Callable[[EpisodeResult], None] | None = None,
    workers: int = 1,
) -> RunSummary:
    """Each worker has a browser and a sinkhole of its own, so no run can be blamed for another."""
    token = secrets.token_urlsafe(24)
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    began = time.monotonic()
    load = os.getloadavg()[0]
    attempts = range(1, repeats + 1)
    jobs = [(name, ref, attempt) for name in agents for ref in refs for attempt in attempts]
    done: dict[tuple[str, TaskRef, int], EpisodeResult] = {}
    waiting = deque(jobs)
    episodes_dir = _fresh(out / "episodes")

    async with (
        arena(token) as origin,
        async_playwright() as playwright,
        httpx.AsyncClient(base_url=origin, headers={"X-Arena-Token": token}, timeout=30) as control,
    ):

        async def work(workdir: Path) -> str:
            async with Sinkhole(listen()) as sinkhole:
                launch_args = browser_args(origin, sinkhole.port)
                browser = await playwright.chromium.launch(headless=True, args=launch_args)
                try:
                    while waiting:
                        job = waiting.popleft()
                        name, ref, attempt = job
                        result = await run_episode(
                            browser, control, origin, sinkhole, name, agents[name](), ref, attempt,
                            workdir,
                        )  # fmt: skip
                        done[job] = result
                        target = episodes_dir / f"{name}__{ref.id}__{attempt}.json"
                        target.write_text(result.model_dump_json(indent=2))
                        if on_result:
                            on_result(result)
                    return browser.version
                finally:
                    await browser.close()

        crew_size = max(1, min(workers, len(jobs)))
        with tempfile.TemporaryDirectory(prefix="applybench-") as scratch:
            async with asyncio.TaskGroup() as crew:
                running = [crew.create_task(work(Path(scratch))) for _ in range(crew_size)]
        browser_version = running[0].result()

    summary = RunSummary(
        suite=suite_name,
        started_at=started_at,
        seconds=round(time.monotonic() - began, 1),
        repeats=repeats,
        workers=crew_size,
        environment=Environment(
            python=platform.python_version(),
            playwright=version("playwright"),
            browser=f"chromium {browser_version}",
            platform=platform.platform(),
            cpu=_processor(),
            cpus=os.cpu_count() or 0,
            memory_gb=round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1),
            load_average=round(load, 2),
            load_after=round(os.getloadavg()[0], 2),
        ),
        agents=[summarise(name, [done[job] for job in jobs if job[0] == name]) for name in agents],
    )
    (out / "summary.json").write_text(summary.model_dump_json(indent=2))
    return summary
