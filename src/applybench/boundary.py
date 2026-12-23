"""A closed room for programs. Linux namespaces do the work, so nobody needs special rights.

In there a program has no network and sees no other processes. What it writes is gone afterwards,
except for one folder, and places that hold answers look empty. The ways out and in are single local
ports. Each of them leads through a socket file to the same port on the other side.

This file also runs by itself inside of the room, so it needs nothing but the standard library.
"""

from __future__ import annotations

import asyncio
import ctypes
import fcntl
import json
import os
import shlex
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Sequence
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path

_ROOM = (
    "unshare", "--map-root-user", "--net", "--ipc", "--pid", "--fork", "--kill-child",
    "--mount-proc",
)  # fmt: skip
_HERE = "127.0.0.1"
# Services listen on socket files in these two, which a network of its own does not cut off.
_SERVICES, SCRATCH = Path("/run"), Path("/tmp").resolve()  # noqa: S108
_SHARED_MEMORY = Path("/dev/shm")  # noqa: S108
_SET_FLAGS, _UP = 0x8914, 0x1
_BIND, _AND_ALL_IN_IT = 0x1000, 0x4000
# The system call mount_setattr. Its number is the same on x86 and ARM.
_CHANGE_MOUNT = 442
_FROM_HERE, _AND_BELOW, _READ_ONLY = -100, 0x8000, 0x1

Line = tuple[asyncio.StreamReader, asyncio.StreamWriter]
Dial = Callable[[], Awaitable[Line]]


@dataclass(frozen=True)
class Room:
    """What is different in there. Everything else can be read, and nothing can be changed."""

    # The one place that can be written to and outlives the room.
    folder: Path
    # Local ports in there that lead outside, and ports in there that are reached from outside.
    ways_out: tuple[int, ...] = ()
    ways_in: tuple[int, ...] = ()
    # Files and folders that look empty, and what is there all the same. The inner place decides.
    hidden: tuple[Path, ...] = ()
    shown: tuple[Path, ...] = ()
    # Numbers of open files that are passed on.
    pipes: tuple[int, ...] = ()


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


async def _connect(dial: Dial, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        far = await dial()
    except OSError:
        writer.close()
        return
    await join((reader, writer), far)


async def _half_a_door(
    folder: Path, from_file: Iterable[int], to_file: Iterable[int]
) -> list[asyncio.Server]:
    """One side of the wall: socket files that lead to local ports, and the other way round."""
    servers = []
    for port in from_file:
        dial: Dial = partial(asyncio.open_connection, _HERE, port)
        way = partial(_connect, dial)
        servers.append(await asyncio.start_unix_server(way, folder / f"{port}.sock"))
    for port in to_file:
        dial = partial(asyncio.open_unix_connection, folder / f"{port}.sock")
        servers.append(await asyncio.start_server(partial(_connect, dial), _HERE, port))
    return servers


@asynccontextmanager
async def doors(room: Room) -> AsyncIterator[None]:
    """The outer half of the ways out and in."""
    servers = await _half_a_door(room.folder, from_file=room.ways_out, to_file=room.ways_in)
    try:
        yield
    finally:
        for server in servers:
            server.close()


def enclosed(command: Sequence[str], room: Room) -> list[str]:
    """The command that runs another one in this room."""
    if missing := [str(it) for it in room.hidden if not it.exists()]:
        # It could come into being later, and then nothing would lie on top of it.
        raise FileNotFoundError(f"cannot hide what is not there: {', '.join(missing)}")
    plan, user = json.dumps(asdict(room), default=str), f"{os.getuid()}:{os.getgid()}"
    return [*_ROOM, sys.executable, "-I", __file__, plan, user, *command]


def porter(command: Sequence[str], room: Room) -> Path:
    """The same as a file, for somebody who starts one and adds arguments of his own."""
    script = room.folder / "start.sh"
    script.write_text(f'#!/bin/sh\nexec {shlex.join(enclosed(command, room))} "$@"\n')
    script.chmod(0o700)
    return script


def obstacle() -> str:
    """Why this machine cannot close a room, or nothing when it can."""
    if shutil.which(_ROOM[0]) is None:
        return "there is no unshare, which comes with util-linux"
    with tempfile.TemporaryDirectory() as folder:
        room = enclosed(["true"], Room(Path(folder)))
        tried = subprocess.run(room, capture_output=True, text=True, check=False)  # noqa: S603
    words = tried.stderr.strip().splitlines()
    return "" if tried.returncode == 0 else words[-1] if words else "unshare failed"


def _ask(call: str, place: Path, *words: object) -> None:
    """A system call that does all of it or fails. The mount program differs between systems."""
    if getattr(ctypes.CDLL(None, use_errno=True), call)(*words):
        number = ctypes.get_errno()
        raise OSError(number, f"cannot cover or protect {place}: {os.strerror(number)}")


def _mount(source: str, place: Path, kind: bytes | None = None, flags: int = 0) -> None:
    where = os.fsencode(place)
    _ask("mount", place, os.fsencode(source), where, kind, ctypes.c_ulong(flags), None)


def _change(place: Path, on: int = 0, off: int = 0, reach: int = 0) -> None:
    wish = struct.pack("4Q", on, off, 0, 0)
    _ask(
        "syscall", place, ctypes.c_long(_CHANGE_MOUNT), ctypes.c_long(_FROM_HERE),
        os.fsencode(place), ctypes.c_long(reach), wish, ctypes.c_long(len(wish)),
    )  # fmt: skip


def _put_back(original: int, place: Path) -> None:
    """Of a folder that was covered this is there again."""
    there = f"/proc/self/fd/{original}"
    if not place.exists():
        place.parent.mkdir(parents=True, exist_ok=True)
        if Path(there).is_dir():
            place.mkdir()
        else:
            place.touch()
    _mount(there, place, flags=_BIND | _AND_ALL_IN_IT)


def _furnish(room: Room) -> None:
    """Covers what must not be seen and protects everything but the folder of the room."""
    # An open file leads to the original, whatever lies on top of its name by then.
    originals = {it: os.open(it, os.O_PATH) for it in (*room.shown, room.folder)}
    covers = {_SERVICES, SCRATCH, *room.hidden}
    for place in sorted({*covers, *originals}, key=lambda it: len(it.parts)):
        if place in originals:
            _put_back(originals[place], place)
        elif place.is_dir():
            _mount("none", place, b"tmpfs")
        elif place.exists():
            _mount("/dev/null", place, flags=_BIND)
    for original in originals.values():
        os.close(original)
    _mount("none", _SHARED_MEMORY, b"tmpfs")
    _change(Path("/"), on=_READ_ONLY, reach=_AND_BELOW)
    for place in (room.folder, SCRATCH, _SHARED_MEMORY, Path("/proc")):
        _change(place, off=_READ_ONLY)


def _wake_loopback() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as any_socket:
        fcntl.ioctl(any_socket, _SET_FLAGS, struct.pack("16sH22x", b"lo", _UP))


async def _inside(room: Room, user: str, command: Sequence[str]) -> int:
    _wake_loopback()
    await _half_a_door(room.folder, from_file=room.ways_in, to_file=room.ways_out)
    uid, gid = user.split(":")
    # In a second namespace the program is nobody special and cannot take the covers off again.
    plain = ("unshare", "--user", f"--map-user={uid}", f"--map-group={gid}", "--mount")
    program = await asyncio.create_subprocess_exec(*plain, *command, pass_fds=room.pipes)
    return await program.wait()


def _main(plan: str, user: str, *command: str) -> int:
    given = json.loads(plan)
    places = {name: tuple(map(Path, given[name])) for name in ("hidden", "shown")}
    room = Room(**{**given, **places, "folder": Path(given["folder"])})
    here = Path.cwd()
    _furnish(room)
    # Whoever stays in a folder that was covered still sees the original.
    os.chdir(here if here.is_dir() else room.folder)
    return asyncio.run(_inside(room, user, command))


if __name__ == "__main__":
    sys.exit(_main(*sys.argv[1:]))
