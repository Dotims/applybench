"""Keeps the agent's browser inside the form server, and remembers every attempt to leave."""

from __future__ import annotations

import asyncio
import socket
from contextlib import suppress
from types import TracebackType
from typing import Self
from urllib.parse import urlsplit

from playwright.async_api import ProxySettings

LOCAL_FILE = "a local file"
# Calls between browsers would otherwise go around the proxy.
BROWSER_ARGS = ("--force-webrtc-ip-handling-policy=disable_non_proxied_udp",)
_LOCAL_SCHEMES = ("data", "about", "blob")
_REFUSAL = b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
_WAY_IS_OPEN = b"HTTP/1.1 200 Connection established\r\n\r\n"


def site(address: str) -> str:
    """Host of a URL or of a `host:port` pair, with the port kept only when it is unusual."""
    address = address.removeprefix("view-source:")
    parts = urlsplit(address if "//" in address else f"//{address}")
    if parts.scheme == "file":
        return LOCAL_FILE
    try:
        port = parts.port
    except ValueError:
        port = None
    host = parts.hostname or "unknown"
    return host if port in (None, 80, 443) else f"{host}:{port}"


def inside(url: str, origin: str) -> bool:
    """True only for the form server itself and for addresses that never touch the network."""
    parts, home = urlsplit(url), urlsplit(origin)
    if parts.scheme in _LOCAL_SCHEMES:
        return True
    try:
        same_port = parts.port == home.port
    except ValueError:
        return False
    same_host = parts.scheme == home.scheme and parts.hostname == home.hostname
    return same_host and same_port and not parts.username and not parts.password


def _target(request_line: str) -> str | None:
    """The host a browser asks its proxy for. Other programs may knock too: they name none."""
    words = request_line.split()
    return site(words[1]) if len(words) == 3 and words[2].startswith("HTTP/") else None


async def _copy(source: asyncio.StreamReader, sink: asyncio.StreamWriter) -> None:
    with suppress(OSError):
        while data := await source.read(65536):
            sink.write(data)
            await sink.drain()


class Sinkhole:
    """A proxy that leads to the form server only. It records every other host asked for."""

    def __init__(self, held: socket.socket, origin: str) -> None:
        self.port: int = held.getsockname()[1]
        self._held = held
        self._home = urlsplit(origin)
        self._hosts: set[str] = set()
        self._busy: set[asyncio.Task[None] | None] = set()
        self._server: asyncio.Server | None = None

    def settings(self) -> ProxySettings:
        """For the browser, and for the requests Playwright sends without one."""
        # Loopback skips a proxy by default, which would leave other local services reachable.
        bypass = f"<-loopback>,{self._home.netloc}"
        return {"server": f"http://127.0.0.1:{self.port}", "bypass": bypass}

    async def _answer(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        self._busy.add(task)
        try:
            line = (await asyncio.wait_for(reader.readline(), timeout=2)).decode("latin-1")
            if line.split()[:2] == ["CONNECT", self._home.netloc]:
                await self._lead_home(reader, writer)
                return
            host = _target(line)
            if host:
                self._hosts.add(host)
            writer.write(_REFUSAL)
            await writer.drain()
        except (TimeoutError, OSError, ValueError):
            pass
        finally:
            self._busy.discard(task)
            writer.close()

    async def _lead_home(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Requests without a browser know no exception for a single port, so they come here."""
        while (await reader.readline()).strip():
            pass
        answers, questions = await asyncio.open_connection(self._home.hostname, self._home.port)
        writer.write(_WAY_IS_OPEN)
        ways = [
            asyncio.create_task(_copy(reader, questions)),
            asyncio.create_task(_copy(answers, writer)),
        ]
        try:
            await asyncio.wait(ways, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for way in ways:
                way.cancel()
            questions.close()

    def drain(self) -> set[str]:
        """Hosts asked for since the last call."""
        hosts, self._hosts = self._hosts, set()
        return hosts

    async def __aenter__(self) -> Self:
        self._server = await asyncio.start_server(self._answer, sock=self._held)
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        if self._server:
            self._server.close()
            for task in self._busy:
                if task:
                    task.cancel()
            await self._server.wait_closed()
