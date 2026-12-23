"""Numbers for Prometheus about the service itself."""

from __future__ import annotations

import time
from collections.abc import MutableMapping
from typing import Any

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    ProcessCollector,
    generate_latest,
)
from sqlalchemy import Engine, QueuePool
from starlette.types import ASGIApp, Message, Receive, Scope, Send

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)
METHODS = frozenset({"GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"})


class Metrics:
    def __init__(self, engine: Engine) -> None:
        # One of its own, so two services in one process do not add up.
        self.registry = CollectorRegistry()
        ProcessCollector(registry=self.registry)
        self.seconds = Histogram(
            "applybench_request_seconds",
            "Time from a request to the end of its answer.",
            ("method", "route", "status"),
            buckets=BUCKETS,
            registry=self.registry,
        )
        self.forms = Counter(
            "applybench_forms_judged",
            "Forms that were sent and judged, by whether the sender had come to the same verdict.",
            ("agreed",),
            registry=self.registry,
        )
        self.events = Counter(
            "applybench_events_received",
            "Events in the records that were sent.",
            registry=self.registry,
        )
        self.runs = Counter(
            "applybench_runs_closed",
            "Runs that were let into the rankings.",
            registry=self.registry,
        )
        busy = Gauge(
            "applybench_database_connections_busy",
            "Connections to PostgreSQL that are in use.",
            registry=self.registry,
        )
        most = Gauge(
            "applybench_database_connections_max",
            "Connections to PostgreSQL that can be in use at once.",
            registry=self.registry,
        )
        pool = engine.pool
        if isinstance(pool, QueuePool):
            busy.set_function(pool.checkedout)
            most.set(pool.size())
        for agreed in ("yes", "no"):
            self.forms.labels(agreed)

    def text(self) -> bytes:
        return generate_latest(self.registry)


def _asked(scope: MutableMapping[str, Any]) -> tuple[str, str]:
    """The method and the pattern of the address. A client can make up any number of others, and
    each would be a series of its own."""
    method = scope["method"] if scope["method"] in METHODS else "other"
    return method, getattr(scope.get("route"), "path", "none")


class Watch:
    """Measures every request."""

    def __init__(self, app: ASGIApp, metrics: Metrics) -> None:
        self.app = app
        self.metrics = metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status = 500

        async def noted(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        began = time.perf_counter()
        try:
            await self.app(scope, receive, noted)
        finally:
            seconds = time.perf_counter() - began
            self.metrics.seconds.labels(*_asked(scope), str(status)).observe(seconds)
