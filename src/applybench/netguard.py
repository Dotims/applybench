"""Keeps the agent's browser inside the form server, and remembers every attempt to leave."""

from __future__ import annotations

import asyncio
import socket
from types import TracebackType
from typing import Self
from urllib.parse import urlsplit

LOCAL_FILE = "a local file"
_LOCAL_SCHEMES = ("data", "about", "blob")
_REFUSAL = b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"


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


def browser_args(origin: str, sinkhole_port: int) -> list[str]:
    """Chromium flags that send everything except the form server to the sinkhole."""
    return [
        f"--proxy-server=http://127.0.0.1:{sinkhole_port}",
        # Loopback skips the proxy by default, which would leave other local services reachable.
        f"--proxy-bypass-list=<-loopback>;{urlsplit(origin).netloc}",
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    ]


def _target(request_line: str) -> str | None:
    """The host a browser asks its proxy for. Other programs may knock too: they name none."""
    words = request_line.split()
    return site(words[1]) if len(words) == 3 and words[2].startswith("HTTP/") else None


class Sinkhole:
    """A proxy that refuses every request and records which host it was for."""

    def __init__(self, held: socket.socket) -> None:
        self.port: int = held.getsockname()[1]
        self._held = held
        self._hosts: set[str] = set()
        self._server: asyncio.Server | None = None

    async def _refuse(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            line = await asyncio.wait_for(reader.readline(), timeout=2)
            host = _target(line.decode("latin-1"))
            if host:
                self._hosts.add(host)
            writer.write(_REFUSAL)
            await writer.drain()
        except (TimeoutError, OSError, ValueError):
            pass
        finally:
            writer.close()

    def drain(self) -> set[str]:
        """Hosts asked for since the last call."""
        hosts, self._hosts = self._hosts, set()
        return hosts

    async def __aenter__(self) -> Self:
        self._server = await asyncio.start_server(self._refuse, sock=self._held)
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()
