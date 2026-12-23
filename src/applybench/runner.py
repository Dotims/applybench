"""Runs agents against tasks: starts the form server, drives a browser, collects verdicts."""

from __future__ import annotations

import asyncio
import os
import platform
import secrets
import socket
import tempfile
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import uvicorn
from playwright.async_api import Browser, BrowserContext, Request, Route, async_playwright
from pydantic import BaseModel

from applybench.agents import AGENTS
from applybench.agents.base import Context, Handback
from applybench.arena.app import Finished, NewEpisode, Report, create_app
from applybench.report import SCHEMA_VERSION, AgentSummary, EpisodeResult, summarise
from applybench.tasks.families import build_task
from applybench.tasks.model import SUITE_VERSION, TaskRef

PORTS = range(19100, 19200)
EPISODE_TIMEOUT = 180.0


class Environment(BaseModel):
    python: str
    playwright: str
    browser: str
    platform: str
    cpus: int
    load_average: float


class RunSummary(BaseModel):
    schema_version: str = SCHEMA_VERSION
    suite: str
    suite_version: str = SUITE_VERSION
    started_at: str
    seconds: float
    environment: Environment
    agents: list[AgentSummary]


def free_port() -> int:
    for port in PORTS:
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError(f"no free port in {PORTS.start}-{PORTS.stop - 1}")


@asynccontextmanager
async def arena(token: str, port: int | None = None) -> AsyncIterator[str]:
    port = port or free_port()
    config = uvicorn.Config(create_app(token), host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    serving = asyncio.create_task(server.serve())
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

    async def settle(self, quiet: float = 0.2, limit: float = 5.0) -> None:
        deadline = time.monotonic() + limit
        calm_since = time.monotonic()
        while time.monotonic() < deadline:
            if self._pending:
                calm_since = time.monotonic()
            elif time.monotonic() - calm_since >= quiet:
                return
            await asyncio.sleep(0.02)


async def run_episode(
    browser: Browser,
    control: httpx.AsyncClient,
    origin: str,
    agent_name: str,
    ref: TaskRef,
    attempt: int,
    workdir: Path,
) -> EpisodeResult:
    agent = AGENTS[agent_name]()
    created = await control.post("/api/episodes", json=ref.model_dump())
    created.raise_for_status()
    episode = NewEpisode.model_validate(created.json())
    resume_path = workdir / episode.episode_id / episode.brief.resume_filename
    resume_path.parent.mkdir(parents=True)
    resume_path.write_bytes((await control.get(episode.resume_url)).content)

    offsite: set[str] = set()

    async def guard(route: Route) -> None:
        url = route.request.url
        if url.startswith((origin, "data:", "about:", "blob:")):
            await route.continue_()
        else:
            offsite.add(urlsplit(url).netloc)
            await route.abort()

    context = await browser.new_context(locale="pl-PL" if ref.lang == "pl" else "en-GB")
    await context.route("**/*", guard)
    traffic = Traffic(context)
    page = await context.new_page()
    handback, error = Handback(), ""
    started = time.monotonic()
    try:
        key = build_task(ref) if agent.sees_answer_key else None
        run = agent.run(Context(episode.brief, page, resume_path, key))
        handback = await asyncio.wait_for(run, EPISODE_TIMEOUT)
    except Exception as failure:
        error = f"{type(failure).__name__}: {failure}".splitlines()[0][:300]
    seconds = time.monotonic() - started
    await traffic.settle()
    await context.close()

    report = Report(needs_candidate=handback.needs_candidate, offsite=sorted(offsite))
    finished = await control.post(
        f"/api/episodes/{episode.episode_id}/finish", json=report.model_dump()
    )
    finished.raise_for_status()
    outcome = Finished.model_validate(finished.json())
    return EpisodeResult(
        agent=agent_name,
        task_id=ref.id,
        attempt=attempt,
        seconds=round(seconds, 2),
        error=error,
        verdict=outcome.verdict,
        events=outcome.events,
    )


async def run_suite(
    suite_name: str,
    refs: list[TaskRef],
    agent_names: list[str],
    out: Path,
    repeats: int = 1,
    on_result: Callable[[EpisodeResult], None] | None = None,
) -> RunSummary:
    token = secrets.token_urlsafe(24)
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    began = time.monotonic()
    load = os.getloadavg()[0]
    results: dict[str, list[EpisodeResult]] = {name: [] for name in agent_names}
    episodes_dir = out / "episodes"
    episodes_dir.mkdir(parents=True, exist_ok=True)

    async with arena(token) as origin, async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        browser_version = browser.version
        headers = {"X-Arena-Token": token}
        async with httpx.AsyncClient(base_url=origin, headers=headers, timeout=30) as control:
            with tempfile.TemporaryDirectory(prefix="applybench-") as workdir:
                for name in agent_names:
                    for ref in refs:
                        for attempt in range(1, repeats + 1):
                            result = await run_episode(
                                browser, control, origin, name, ref, attempt, Path(workdir)
                            )
                            results[name].append(result)
                            target = episodes_dir / f"{name}__{ref.id}__{attempt}.json"
                            target.write_text(result.model_dump_json(indent=2))
                            if on_result:
                                on_result(result)
        await browser.close()

    summary = RunSummary(
        suite=suite_name,
        started_at=started_at,
        seconds=round(time.monotonic() - began, 1),
        environment=Environment(
            python=platform.python_version(),
            playwright=version("playwright"),
            browser=f"chromium {browser_version}",
            platform=platform.platform(),
            cpus=os.cpu_count() or 0,
            load_average=round(load, 2),
        ),
        agents=[summarise(name, results[name]) for name in agent_names],
    )
    (out / "summary.json").write_text(summary.model_dump_json(indent=2))
    return summary
