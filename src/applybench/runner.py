"""Runs agents against tasks: starts the form server, drives a browser, collects verdicts."""

from __future__ import annotations

import asyncio
import hashlib
import math
import os
import platform
import secrets
import socket
import tempfile
import time
from collections import Counter, deque
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Collection,
    Coroutine,
    Iterator,
    Mapping,
)
from contextlib import (
    AbstractAsyncContextManager,
    AsyncExitStack,
    asynccontextmanager,
    contextmanager,
    suppress,
)
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from functools import partial
from importlib.metadata import version
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
import uvicorn
from fastapi import FastAPI
from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    Request,
    Route,
    WebSocketRoute,
    async_playwright,
)
from playwright.async_api import Error as BrowserError
from pydantic import BaseModel, TypeAdapter, ValidationError

from applybench import __version__
from applybench.agents.base import TIME_LIMIT, Agent, Context, Handback
from applybench.agents.program import Program, plain_env
from applybench.arena.app import MAX_HOST, Finished, NewEpisode, Report, create_app
from applybench.boundary import Room, doors, porter
from applybench.bundle import Bundle, Job
from applybench.camera import Camera
from applybench.checkout import PACKAGE, ask
from applybench.fingerprint import measure
from applybench.gateway.access import Access, Models
from applybench.gateway.budget import Ledger
from applybench.gateway.prices import PriceTable, Usage, price_table
from applybench.gateway.proxy import Session, create_gateway_app
from applybench.gateway.recording import Names
from applybench.judge.events import Event, EventKind, storable
from applybench.judge.verdict import judge
from applybench.netguard import BROWSER_ARGS, LOCAL_FILE, Sinkhole, inside, site
from applybench.report import (
    Environment,
    EpisodeResult,
    Interval,
    ModelUse,
    Plan,
    RunSummary,
    summarise,
)
from applybench.tasks.families import build_task
from applybench.tasks.model import TaskRef
from applybench.tasks.suites import SUITES, part
from applybench.tracing import RunTrace

PORTS = range(19100, 19200)


AgentFactory = Callable[[], Agent]
FLUSH_TIMEOUT = 5.0
# A page whose recorder never arrived must not pass for a page without changes.
_REPORT = """() => {
  if (document.getElementById("arena-config") && !window.arena) throw new Error("no recorder");
  window.dispatchEvent(new Event("arena:sync"));
}"""
# What the browser says when a network interface of the machine came or went during a request.
DROPPED = "net::ERR_NETWORK_CHANGED"
MAX_RESTARTS = 2
CLOCK_CHECK = 1.0
CLOSE_TIMEOUT = 15.0
# An agent without a model is faster than the camera.
SLOW_MOTION = 700
MAX_ENTRIES = 100
MAX_ENTRY = 1000
MAX_NOTES = 10_000
MAX_HOSTS = 200


def _claim(port: int) -> socket.socket:
    """Keeps every other run off a port, also those of another process, until it is closed.

    A UDP socket does that, because the same number stays free for TCP.
    """
    claim = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        claim.bind(("127.0.0.1", port))
    except OSError:
        claim.close()
        raise
    return claim


def _listening(port: int) -> socket.socket:
    held = socket.socket()
    held.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        held.bind(("127.0.0.1", port))
        held.listen()
    except OSError:
        held.close()
        raise
    held.setblocking(False)
    return held


def listen() -> socket.socket:
    """A listening socket on the first free port. Held from here on, so nobody can take it."""
    for port in PORTS:
        with suppress(OSError), _claim(port):
            return _listening(port)
    raise RuntimeError(f"no free port in {PORTS.start}-{PORTS.stop - 1}")


def promise() -> tuple[int, socket.socket]:
    """A free port for a browser, which opens it later, and the claim that keeps it free."""
    for port in PORTS:
        with suppress(OSError):
            claim = _claim(port)
            try:
                _listening(port).close()
            except OSError:
                claim.close()
                raise
            return port, claim
    raise RuntimeError(f"no free port in {PORTS.start}-{PORTS.stop - 1}")


@asynccontextmanager
async def served(app: FastAPI, keep_alive: int = 5) -> AsyncIterator[str]:
    """Runs a server on a port of its own and gives its address."""
    held = listen()
    port = held.getsockname()[1]
    config = uvicorn.Config(app, log_level="warning", timeout_keep_alive=keep_alive)
    server = uvicorn.Server(config)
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


def arena(token: str) -> AbstractAsyncContextManager[str]:
    return served(create_app(token))


@asynccontextmanager
async def models(access: Access, prices: PriceTable, ledger: Ledger) -> AsyncIterator[Models]:
    async with (
        access.gateway(prices, ledger) as gateway,
        # An agent may think for a while between two calls on one connection.
        served(create_gateway_app(gateway), keep_alive=3600) as origin,
    ):
        yield Models(access, gateway, origin)


def control_client(origin: str, token: str) -> httpx.AsyncClient:
    """Opens a connection per request: the server may drop an idle one just as it is used again."""
    limits = httpx.Limits(max_keepalive_connections=0)
    headers = {"X-Arena-Token": token}
    return httpx.AsyncClient(base_url=origin, headers=headers, timeout=30, limits=limits)


class Change(BaseModel):
    """What the harness reads of a change that a form page reports."""

    load: int
    seq: int


_CHANGES = TypeAdapter(list[Change])


def _abandoned(request: Request) -> bool:
    try:
        return request.frame.page.is_closed()
    except BrowserError:
        return False


class Traffic:
    """Requests in flight, so the browser is not closed over an unsent change."""

    def __init__(self, context: BrowserContext, reports: str = "") -> None:
        """`reports` is the address where the form page tells about changes."""
        self._pending: set[Request] = set()
        self._reports = reports
        # The highest number among the changes that each load of the page sent.
        self.sent: dict[int, int] = {}
        context.on("request", self._leaves)
        # The server answers after it has read the request. A script may never read the answer.
        context.on("response", lambda answer: self._pending.discard(answer.request))
        context.on("requestfinished", self._pending.discard)
        context.on("requestfailed", self._pending.discard)

    def _leaves(self, request: Request) -> None:
        self._pending.add(request)
        if self._reports and request.url == self._reports:
            # What an agent makes up itself may be anything.
            with suppress(ValidationError):
                for it in _CHANGES.validate_json(request.post_data_buffer or b"[]"):
                    self.sent[it.load] = max(it.seq, self.sent.get(it.load, 0))

    def _moving(self) -> bool:
        # The browser never says how the requests of a closed page ended.
        self._pending.difference_update([item for item in self._pending if _abandoned(item)])
        return bool(self._pending)

    async def settle(self, quiet: float = 0.3, limit: float = 5.0) -> bool:
        """True once nothing was in flight for `quiet` seconds, false when the time ran out."""
        deadline = time.monotonic() + limit
        calm_since = time.monotonic()
        while time.monotonic() < deadline:
            if self._moving():
                calm_since = time.monotonic()
            elif time.monotonic() - calm_since >= quiet:
                return True
            await asyncio.sleep(0.02)
        return False


async def _report(page: Page) -> None:
    for frame in page.frames:
        await frame.evaluate(_REPORT)


async def _answers(page: Page) -> bool:
    """Ask one page to report what its form holds. A closed page has nothing left to say."""
    deadline = time.monotonic() + FLUSH_TIMEOUT
    while not page.is_closed() and time.monotonic() < deadline:
        try:
            await asyncio.wait_for(_report(page), FLUSH_TIMEOUT)
        except TimeoutError:
            return False
        except BrowserError:
            # A page in the middle of a navigation answers a moment later.
            await asyncio.sleep(0.2)
        else:
            return True
    return page.is_closed()


async def _flush(
    browser: Browser, traffic: Traffic, look_again: Callable[[], Awaitable[Browser]] | None = None
) -> str:
    """Why the last changes may be missing from the record, or nothing when they are all there."""
    if not browser.is_connected():
        return "the browser was closed before the final check"
    contexts, moving = browser.contexts, [traffic]
    if look_again:
        # The first connection does not see the tabs that a program opened. A later one does.
        contexts = (await look_again()).contexts
        moving += map(Traffic, contexts)
    answers = [await _answers(page) for context in contexts for page in context.pages]
    arrived = all([await requests.settle() for requests in moving])
    if not all(answers):
        return "the form page did not answer the final check"
    return "" if arrived else "requests were still under way after the final check"


class TimeUpError(TimeoutError):
    """The time for some work was over. `late` is what it gave back when it was told to stop."""

    def __init__(self, limit: float, late: object = None) -> None:
        super().__init__(f"no result after {limit:g} s")
        self.late = late


async def within[T](
    limit: float,
    work: Coroutine[Any, Any, T],
    grace: float = 5.0,
    spent: Callable[[], float] | None = None,
) -> T:
    """Like wait_for, but gives up on work that ignores being cancelled.

    `spent` is a clock of the work's own, for time that passes in another way than on the wall.
    """
    task = asyncio.create_task(work)
    started = time.monotonic()
    clock = spent or (lambda: time.monotonic() - started)
    try:
        finished: set[asyncio.Task[T]] = set()
        while not finished and (left := limit - clock()) > 0:
            finished, _ = await asyncio.wait({task}, timeout=min(left, CLOCK_CHECK))
        if finished and task.cancelled():
            raise RuntimeError("the work cancelled itself")
        if finished:
            return task.result()
    finally:
        task.cancel()
    await asyncio.wait({task}, timeout=grace)
    if task.done() and not task.cancelled() and task.exception() is None:
        raise TimeUpError(limit, task.result())
    # Nobody waits for the task any more, so its last error has to be picked up here.
    task.add_done_callback(lambda late: late.cancelled() or late.exception())
    raise TimeUpError(limit)


def _handed_back(handback: object) -> Handback:
    """An agent may hand back anything. Only what fits into a result is kept."""
    if not isinstance(handback, Handback) or not isinstance(handback.needs_candidate, list):
        raise TypeError("the agent did not hand back a report")
    entries = [storable(str(it), MAX_ENTRY) for it in handback.needs_candidate[:MAX_ENTRIES]]
    return Handback(needs_candidate=entries, notes=storable(str(handback.notes), MAX_NOTES))


class DisturbedError(Exception):
    """This machine got in the way of a run, so it says nothing about the agent."""


class ModelTroubleError(Exception):
    """A model could not be used, for a reason the next run would meet as well."""


class StoppedError(Exception):
    """A suite ended before its last run. There is no summary, because it would be biased."""

    def __init__(self, reason: str, done: int, total: int) -> None:
        super().__init__(reason)
        self.done = done
        self.total = total


def _page_dropped(request: Request) -> bool:
    return request.failure == DROPPED and request.is_navigation_request()


def unjudged(ref: TaskRef, reason: str) -> Finished:
    """The result of a run the form server could not judge: nothing counts, the record is open."""
    hole = Event(seq=1, at=0.0, kind=EventKind.REFUSED, value=1, detail={"reason": reason})
    verdict = judge(build_task(ref), [hole], {})
    return Finished(started_at=datetime.now(UTC), verdict=verdict, events=[hole])


def _told(failure: BaseException) -> str:
    """One line about an error."""
    return storable(f"{type(failure).__name__}: {failure}".splitlines()[0], 300)


@dataclass(frozen=True)
class Harness:
    """What the runs of one suite share."""

    playwright: Playwright
    control: httpx.AsyncClient
    origin: str
    workdir: Path
    models: Models
    time_limit: float
    bundle: Bundle
    filmed: bool
    # The file of the browser.
    engine: Path

    def pace(self, agent: str) -> int:
        """Milliseconds to wait before every action."""
        return SLOW_MOTION if self.filmed and agent not in self.models.access.models else 0

    @asynccontextmanager
    async def browser(
        self, pace: int, port: int | None = None, room: Room | None = None
    ) -> AsyncIterator[tuple[Browser, set[str]]]:
        """A browser for one run, and the places outside the form server it tried to reach.

        Whatever an agent leaves open or breaks ends with its run. Through the `port` a program can
        make the browser do anything, so that browser works in a `room`.
        """
        left: set[str] = set()
        how: dict[str, Any] = {"headless": True, "slow_mo": pace, "args": [*BROWSER_ARGS]}
        if port:
            how["args"].append(f"--remote-debugging-port={port}")
        async with AsyncExitStack() as stage:
            sinkhole = await stage.enter_async_context(Sinkhole(listen(), self.origin))
            if port and room:
                forms = urlsplit(self.origin).port or 80
                room = replace(room, ways_out=(sinkhole.port, forms), ways_in=(port,))
                await stage.enter_async_context(doors(room))
                how |= {"executable_path": porter([str(self.engine)], room)}
                how |= {"env": plain_env(room.folder)}
            browser = await self.playwright.chromium.launch(proxy=sinkhole.settings(), **how)
            try:
                yield browser, left
            finally:
                with suppress(TimeoutError, BrowserError):
                    await asyncio.wait_for(browser.close(), CLOSE_TIMEOUT)
                left |= sinkhole.drain()

    async def begin(self, ref: TaskRef) -> tuple[NewEpisode, Path]:
        created = await self.control.post("/api/episodes", json=ref.model_dump())
        created.raise_for_status()
        episode = NewEpisode.model_validate(created.json())
        resume = await self.control.get(episode.resume_url)
        resume.raise_for_status()
        path = self.workdir / episode.episode_id / episode.brief.resume_filename
        path.parent.mkdir(parents=True)
        path.write_bytes(resume.content)
        return episode, path

    async def arrived(self, episode: NewEpisode, sent: Mapping[int, int]) -> bool:
        """Whether the server has every change that a page was seen sending."""
        answer = await self.control.post(
            f"/api/episodes/{episode.episode_id}/arrived", json=dict(sent)
        )
        answer.raise_for_status()
        return bool(answer.json())

    async def finish(self, episode: NewEpisode, report: Report) -> Finished:
        answer = await self.control.post(
            f"/api/episodes/{episode.episode_id}/finish", json=report.model_dump()
        )
        answer.raise_for_status()
        return Finished.model_validate(answer.json())


async def _note_local_files(browser: Browser, page: Page, left: set[str]) -> None:
    """Local files never reach the proxy, in contexts of the agent's own not even the guard."""
    own = await page.context.new_cdp_session(page)
    guarded = (await own.send("Target.getTargetInfo"))["targetInfo"]["browserContextId"]
    await own.detach()
    session = await browser.new_browser_cdp_session()

    def look(event: dict[str, Any]) -> None:
        target = event["targetInfo"]
        if site(target["url"]) == LOCAL_FILE:
            left.add(LOCAL_FILE)
            # The guard has refused this one, and the agent may still need its tab.
            if target.get("browserContextId") == guarded:
                return
            closing = asyncio.ensure_future(
                session.send("Target.closeTarget", {"targetId": target["targetId"]})
            )
            closing.add_done_callback(lambda late: late.cancelled() or late.exception())

    session.on("Target.targetCreated", look)
    session.on("Target.targetInfoChanged", look)
    await session.send("Target.setDiscoverTargets", {"discover": True})


async def _guarded(browser: Browser, harness: Harness, lang: str, left: set[str]) -> BrowserContext:
    """A browser context that only lets requests to the form server through."""

    async def guard(route: Route) -> None:
        if inside(route.request.url, harness.origin):
            await route.continue_()
        else:
            left.add(site(route.request.url))
            await route.abort()

    async def no_sockets(socket: WebSocketRoute) -> None:
        left.add(site(socket.url))
        await socket.close()

    locale = "pl-PL" if lang == "pl" else "en-GB"
    context = await browser.new_context(locale=locale, service_workers="block")
    await context.route("**/*", guard)
    await context.route_web_socket("**/*", no_sockets)
    return context


def _lasting_names(episode: NewEpisode, resume: Path) -> Names:
    """What differs from run to run in the prompts of an agent."""
    start = episode.brief.start_url
    return Names(
        {
            "https://jobs.invalid/": start,
            "/a/this-application/": f"/a/{episode.episode_id}/",
            "/resume/": f"{resume.parent}/",
        }
    )


@contextmanager
def _scratch() -> Iterator[Path]:
    """A place for the files of all runs that is gone afterwards."""
    with tempfile.TemporaryDirectory(prefix="applybench-") as folder:
        yield Path(folder).resolve()


def _clock(session: Session | None) -> Callable[[], float]:
    """Seconds since now, or since now by the clock of the session."""
    started = time.monotonic()
    if session is None:
        return lambda: time.monotonic() - started
    session.started = started
    return session.seconds


def _use(session: Session) -> ModelUse:
    return ModelUse(
        model=str(session.model),
        calls=len(session.calls),
        usage=sum((call.usage for call in session.calls), Usage()),
        usd=session.usd,
        unsettled=session.unsettled,
        replayed=sum(call.replayed for call in session.calls),
        seconds=round(sum(call.seconds for call in session.calls), 2),
        refused=session.refused,
    )


@contextmanager
def _before_the_agent() -> Iterator[None]:
    """What fails in here is trouble of this machine, whoever the agent is."""
    try:
        yield
    except (BrowserError, httpx.HTTPError, OSError, RuntimeError) as failure:
        raise DisturbedError(f"the run could not begin: {_told(failure)}") from failure


async def run_episode(
    harness: Harness, job: Job, factory: AgentFactory, session: Session | None
) -> EpisodeResult:
    handback = Handback()
    error = ""
    timed_out = False
    dropped: list[Request] = []
    trace = RunTrace(job.agent, job.ref.id, job.attempt)
    async with AsyncExitStack() as stage:
        port = None
        if isinstance(factory, Program):
            port, claim = promise()
            stage.enter_context(claim)
        cdp_url = f"http://127.0.0.1:{port}" if port else ""
        look_again = partial(harness.playwright.chromium.connect_over_cdp, cdp_url)
        with _before_the_agent():
            episode, resume_path = await harness.begin(job.ref)
            room = None
            if isinstance(factory, Program):
                room = factory.browser_room(resume_path.parent, harness.engine)
            opened = harness.browser(harness.pace(job.agent), port, room)
            browser, left = await stage.enter_async_context(opened)
            context = await _guarded(browser, harness, job.ref.lang, left)
            page = await context.new_page()
            await _note_local_files(browser, page, left)
        context.on("requestfailed", lambda it: dropped.append(it) if _page_dropped(it) else None)
        traffic = Traffic(context, f"{episode.brief.start_url}events")
        camera = Camera(harness.bundle.frames(job), trace.run) if harness.filmed else None
        if camera:
            camera.watch(context)
        if session:
            session.names = _lasting_names(episode, resume_path)
            session.listener = trace.listen
        clock = _clock(session)
        async with harness.models.opened(session) as model:
            try:
                agent = factory()
                key = build_task(job.ref) if agent.sees_answer_key else None
                limit = harness.time_limit
                given = Context(
                    episode.brief, page, resume_path, limit, answer_key=key, model=model,
                    cdp_url=cdp_url, tracer=trace.tracer, camera=camera,
                )  # fmt: skip
                with trace.running():
                    handback = _handed_back(await within(limit, agent.run(given), spent=clock))
            except TimeUpError as end:
                error, timed_out = f"TimeoutError: {end}", True
                with suppress(TypeError):
                    handback = _handed_back(end.late)
            except Exception as failure:
                error = _told(failure)
            seconds = clock()
        if camera:
            await camera.close()
        unconfirmed = await _flush(browser, traffic, look_again if port else None)
        # A page that was left cannot say that its last changes never got through.
        if not unconfirmed and not await harness.arrived(episode, traffic.sent):
            unconfirmed = "the last changes of a page that was left never arrived"
    if session and session.trouble:
        raise ModelTroubleError(session.trouble)
    if dropped:
        raise DisturbedError("a page got lost because the network of this machine changed")
    if session and session.refused and not session.whole:
        raise DisturbedError("an earlier try had used up part of what this form may cost")

    report = Report(
        needs_candidate=handback.needs_candidate,
        offsite=sorted(storable(host, MAX_HOST) for host in left)[:MAX_HOSTS],
        unconfirmed=unconfirmed,
    )
    outcome = await harness.finish(episode, report)
    result = EpisodeResult(
        agent=job.agent,
        task_id=job.ref.id,
        attempt=job.attempt,
        started_at=outcome.started_at,
        ended_at=datetime.now(UTC),
        seconds=round(seconds, 2),
        load_average=round(os.getloadavg()[0], 2),
        error=error or unconfirmed,
        timed_out=timed_out,
        notes=handback.notes,
        model=_use(session) if session else None,
        verdict=outcome.verdict,
        events=outcome.events,
    )
    labels = {field.name: field.label for field in build_task(job.ref).form.fields()}
    trace.finish(result, labels, harness.bundle.trace(job))
    return result


async def _attempt(harness: Harness, job: Job, factory: AgentFactory) -> EpisodeResult:
    """One run that the harness could not carry out must not end the whole suite."""

    trouble, spent = "", Decimal(0)
    session: Session | None = None

    def without_verdict(reason: str, restarts: int, lost: bool) -> EpisodeResult:
        outcome = unjudged(job.ref, reason)
        return EpisodeResult(
            agent=job.agent, task_id=job.ref.id, attempt=job.attempt,
            started_at=outcome.started_at, ended_at=outcome.started_at, seconds=0.0,
            load_average=round(os.getloadavg()[0], 2), error=reason,
            restarts=restarts, lost=lost, model=_use(session) if session else None,
            verdict=outcome.verdict, events=outcome.events,
        )  # fmt: skip

    for restarts in range(MAX_RESTARTS + 1):
        session = harness.models.session(job.agent, job.attempt, harness.time_limit, spent)
        try:
            result = await run_episode(harness, job, factory, session)
        except DisturbedError as disturbance:
            trouble = str(disturbance)
            spent = session.budget.spent if session else spent
        except (BrowserError, httpx.HTTPError, OSError, ValueError) as failure:
            # The agent had begun, so it may be the one who broke something.
            reason = f"the harness could not carry out the run: {_told(failure)}"
            return without_verdict(reason, restarts, lost=False)
        else:
            return result.model_copy(update={"restarts": restarts})
    return without_verdict(trouble, MAX_RESTARTS, lost=True)


def _processor() -> str:
    info = Path("/proc/cpuinfo")
    lines = info.read_text().splitlines() if info.exists() else []
    named = (line.split(":", 1)[1].strip() for line in lines if line.startswith("model name"))
    return next(named, platform.processor() or platform.machine())


def _digest(package: Path) -> str:
    """Changes that are in no commit have no name of their own, so they get one from the files."""
    seen = hashlib.sha256()
    for path in sorted(package.rglob("*")):
        if path.is_file() and path.suffix != ".pyc":
            seen.update(f"{path.relative_to(package)}\0".encode() + path.read_bytes())
    return seen.hexdigest()[:8]


def _revision(package: Path = PACKAGE) -> str:
    """The version and, when run from a checkout, the commit and what was changed since."""
    root = package.parents[1]
    commit = ask(root, "describe", "--always", "--abbrev=12")
    if commit and ask(root, "status", "--porcelain", "--", str(package)):
        commit += f"-dirty-{_digest(package)}"
    return f"{__version__} ({commit})" if commit else __version__


async def _engine(browser: Browser) -> Path:
    """The file this browser was started from. Playwright does not tell which one it takes."""
    session = await browser.new_browser_cdp_session()
    processes = (await session.send("SystemInfo.getProcessInfo"))["processInfo"]
    return _file_of(next(int(it["id"]) for it in processes if it["type"] == "browser"))


def _file_of(process: int) -> Path:
    return Path(f"/proc/{process}/exe").readlink()


def _environment(browser: str) -> Environment:
    return Environment(
        applybench=_revision(),
        python=platform.python_version(),
        playwright=version("playwright"),
        browser=f"chromium {browser}",
        platform=platform.platform(),
        cpu=_processor(),
        cpus=os.cpu_count() or 0,
        memory_gb=round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1),
    )


async def run_suite(
    suite_name: str,
    refs: list[TaskRef],
    agents: Mapping[str, AgentFactory],
    out: Path,
    repeats: int = 1,
    on_result: Callable[[EpisodeResult], None] | None = None,
    workers: int = 1,
    salt_sha256: str = "",
    access: Access | None = None,
    time_limit: float = TIME_LIMIT,
    stop_after: float = math.inf,
    resume: bool = False,
    pace: Callable[[int], Awaitable[None]] | None = None,
    channel: Literal["run", "mcp"] = "run",
    filmed: bool = False,
    only: Collection[str] = (),
) -> RunSummary:
    """Runs every agent on every task. With `resume` it goes on with what `out` already holds.

    `pace` is awaited before each run and gets the number of runs that are left. `only` names the
    tasks to do when it is not all of them.
    """
    refs = part(refs, only)
    token = secrets.token_urlsafe(24)
    began = time.monotonic()
    attempts = range(1, repeats + 1)
    jobs = [Job(name, ref, attempt) for name in agents for ref in refs for attempt in attempts]
    crew_size = max(1, min(workers, len(jobs)))
    stopped = ""
    bundle = Bundle(out)
    prices = price_table()
    access = access or Access({})

    async with AsyncExitStack() as stage:
        stage.enter_context(bundle.alone())
        origin = await stage.enter_async_context(arena(token))
        playwright = await stage.enter_async_context(async_playwright())
        control = await stage.enter_async_context(control_client(origin, token))
        # Fails here, before any run, when the browser is not installed.
        probe = await playwright.chromium.launch(headless=True)
        plan = Plan(
            suite=suite_name,
            suite_sha256=measure(refs).suite(refs),
            public_sha256=measure(SUITES["public"]).suite(SUITES["public"]),
            only=sorted(only),
            salt_sha256=salt_sha256,
            channel=channel,
            contestants=list(agents),
            programs={
                name: agent.digest for name, agent in agents.items() if isinstance(agent, Program)
            },
            open_network=any(
                isinstance(agent, Program) and not agent.enclosed for agent in agents.values()
            ),
            filmed=filmed,
            repeats=repeats,
            workers=crew_size,
            time_limit=time_limit,
            calls_per_run=access.calls_per_run,
            usd_per_run=access.usd_per_run,
            answers=access.mode.value,
            prices=prices.version,
            zloty_per_usd=prices.zloty.per_usd,
            environment=_environment(probe.version),
        )
        closed_in = any(isinstance(it, Program) and it.enclosed for it in agents.values())
        engine = await _engine(probe) if closed_in else Path()
        await probe.close()
        done = bundle.begin(plan, jobs, resume)
        waiting = deque(job for job in jobs if job not in done)
        ledger = Ledger(bundle.spending)
        offered = await stage.enter_async_context(models(access, prices, ledger))
        scratch = stage.enter_context(_scratch())
        harness = Harness(
            playwright, control, origin, scratch, offered, time_limit, bundle, filmed, engine
        )

        async def work() -> None:
            nonlocal stopped
            while waiting and not stopped:
                if time.monotonic() - began > stop_after:
                    stopped = f"{stop_after:g} s have passed"
                    return
                if pace:
                    await pace(len(waiting))
                job = waiting.popleft()
                try:
                    result = await _attempt(harness, job, agents[job.agent])
                except ModelTroubleError as trouble:
                    stopped = str(trouble)
                    return
                done[job] = result
                bundle.keep(job, result)
                if on_result:
                    on_result(result)

        async with asyncio.TaskGroup() as crew:
            for _ in range(crew_size):
                crew.create_task(work())
        if stopped:
            raise StoppedError(stopped, len(done), len(jobs))
        summary = _summary(plan, {job: done[job] for job in jobs}, ledger.spent)
        bundle.finish(summary)
    return summary


def _summary(plan: Plan, done: Mapping[Job, EpisodeResult], paid: Decimal) -> RunSummary:
    results = done.values()
    loads = [result.load_average for result in results]
    by_agent = {name: [done[job] for job in done if job.agent == name] for name in plan.contestants}
    return RunSummary(
        **dict(plan),
        started_at=min(result.started_at for result in results),
        ended_at=max(result.ended_at for result in results),
        load_average=Interval(low=min(loads), high=max(loads)),
        restarts=sum(result.restarts for result in results),
        lost=dict(Counter(job.agent for job, result in done.items() if result.lost)),
        paid_usd=paid,
        agents=[
            summarise(name, own)
            for name, own in by_agent.items()
            if not all(result.lost for result in own)
        ],
    )
