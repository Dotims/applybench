"""A closed room for programs. Linux namespaces do the work, so nobody needs special rights.

In there a program has no network, sees no other processes, finds the folders with the answers
empty and can write to its own folder only. The one way out are the local ports it was given. Each
of them leads through a socket file to the same port outside.

This file also runs by itself inside of the room, so it needs nothing but the standard library.
"""

from __future__ import annotations

import asyncio
import ctypes
import fcntl
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Sequence
from contextlib import asynccontextmanager, suppress
from functools import partial
from pathlib import Path

_ROOM = ("unshare", "--map-root-user", "--net", "--pid", "--fork", "--kill-child", "--mount-proc")
# Services such as Docker listen on socket files, which a network of its own does not cut off.
_SERVICES = Path("/run")
_DESKTOP = Path("/tmp/.X11-unix")  # noqa: S108
_SHARED_MEMORY = Path("/dev/shm")  # noqa: S108
_SET_FLAGS, _UP = 0x8914, 0x1
# The system call mount_setattr. Its number is the same on x86 and ARM.
_CHANGE_MOUNT = 442
_FROM_HERE, _AND_BELOW, _READ_ONLY = -100, 0x8000, 0x1

Line = tuple[asyncio.StreamReader, asyncio.StreamWriter]


async def _copy(source: asyncio.StreamReader, sink: asyncio.StreamWriter) -> None:
    with suppress(OSError):
        while data := await source.read(65536):
            sink.write(data)
            await sink.drain()


async def join(one: Line, other: Line) -> None:
    """Passes everything on in both directions until one side hangs up."""
    ways = [asyncio.create_task(_copy(a[0], b[1])) for a, b in ((one, other), (other, one))]
    try:
        await asyncio.wait(ways, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for way in ways:
            way.cancel()
        for _, writer in (one, other):
            writer.close()


async def _connect(
    dial: Callable[[], Awaitable[Line]], reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> None:
    try:
        far = await dial()
    except OSError:
        writer.close()
        return
    await join((reader, writer), far)


def _door(folder: Path, port: int) -> Path:
    return folder / f"{port}.sock"


@asynccontextmanager
async def doors(folder: Path, ports: Iterable[int]) -> AsyncIterator[None]:
    """The outer half: socket files that lead to local ports."""
    open_doors = [
        await asyncio.start_unix_server(
            partial(_connect, partial(asyncio.open_connection, "127.0.0.1", port)),
            _door(folder, port),
        )
        for port in ports
    ]
    try:
        yield
    finally:
        for door in open_doors:
            door.close()


def enclosed(
    command: Sequence[str], folder: Path, ports: Iterable[int], hidden: Iterable[Path]
) -> list[str]:
    """The command that runs another one in a closed room.

    Only `folder` can be written to, and it is there even when it lies in a hidden one.
    """
    given = [str(folder.resolve()), ",".join(map(str, ports)), f"{os.getuid()}:{os.getgid()}"]
    covered = [str(place.resolve()) for place in hidden if place.is_dir()]
    return [*_ROOM, sys.executable, "-I", __file__, *given, *covered, "--", *command]


def obstacle() -> str:
    """Why this machine cannot close a room, or nothing when it can."""
    if shutil.which(_ROOM[0]) is None:
        return "there is no unshare, which comes with util-linux"
    with tempfile.TemporaryDirectory() as folder:
        room = enclosed(["true"], Path(folder), [], [])
        tried = subprocess.run(room, capture_output=True, text=True, check=False)  # noqa: S603
    words = tried.stderr.strip().splitlines()
    return "" if tried.returncode == 0 else words[-1] if words else "unshare failed"


def _mount(*how: str | Path) -> None:
    subprocess.run(["mount", *how], check=True)  # noqa: S603, S607


def _change(place: Path, on: int = 0, off: int = 0, reach: int = 0) -> None:
    """Asks the kernel, which does all of it or fails.

    The mount program of Ubuntu 24.04 takes `ro=recursive` and protects the top mount only.
    """
    wish = struct.pack("4Q", on, off, 0, 0)
    kernel = ctypes.CDLL(None, use_errno=True).syscall
    long = ctypes.c_long
    if kernel(
        long(_CHANGE_MOUNT), long(_FROM_HERE), os.fsencode(place), long(reach), wish,
        long(len(wish)),
    ):  # fmt: skip
        number = ctypes.get_errno()
        raise OSError(number, f"cannot protect {place}: {os.strerror(number)}")


def _furnish(folder: Path, hidden: Iterable[Path]) -> None:
    """Covers what the program must not see and protects everything but its own folder."""
    own = _SERVICES / "own"
    _mount("-t", "tmpfs", "none", _SERVICES)
    own.mkdir()
    _mount("--bind", folder, own)
    for place in (*hidden, _DESKTOP):
        if place.is_dir():
            _mount("-t", "tmpfs", "none", place)
    folder.mkdir(parents=True, exist_ok=True)
    _mount("--bind", own, folder)
    subprocess.run(["umount", own], check=True)  # noqa: S603, S607
    _mount("-t", "tmpfs", "none", _SHARED_MEMORY)
    _change(Path("/"), on=_READ_ONLY, reach=_AND_BELOW)
    for place in (folder, _SHARED_MEMORY, Path("/proc")):
        _change(place, off=_READ_ONLY)


def _wake_loopback() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as any_socket:
        fcntl.ioctl(any_socket, _SET_FLAGS, struct.pack("16sH22x", b"lo", _UP))


async def _inside(folder: Path, ports: Sequence[int], user: str, command: Sequence[str]) -> int:
    _wake_loopback()
    for port in ports:
        dial = partial(asyncio.open_unix_connection, _door(folder, port))
        await asyncio.start_server(partial(_connect, dial), "127.0.0.1", port)
    uid, gid = user.split(":")
    # In a second namespace the program is nobody special and cannot take the covers off again.
    plain = ("unshare", "--user", f"--map-user={uid}", f"--map-group={gid}", "--mount")
    program = await asyncio.create_subprocess_exec(*plain, *command)
    return await program.wait()


def _main(arguments: Sequence[str]) -> int:
    folder, ports, user, *rest = arguments
    cut = rest.index("--")
    _furnish(Path(folder), map(Path, rest[:cut]))
    numbers = [int(port) for port in ports.split(",") if port]
    return asyncio.run(_inside(Path(folder), numbers, user, rest[cut + 1 :]))


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
