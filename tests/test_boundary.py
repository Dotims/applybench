"""The closed room itself: what is there, what is not, and what is left of it. No browser."""

import asyncio
import os
import socket
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from applybench.agents.program import LONGEST_REPORT, _handed_in, _named
from applybench.boundary import Room, doors, enclosed, obstacle
from applybench.runner import listen

pytestmark = pytest.mark.skipif(bool(obstacle()), reason=f"no room for programs here: {obstacle()}")

SHARED = """
import ctypes, sys
kernel = ctypes.CDLL(None)
kernel.shmat.restype = ctypes.c_void_p
piece = kernel.shmget(0x4B425031, 4096, 0o1600)
place = ctypes.c_void_p(kernel.shmat(piece, None, 0))
print(ctypes.string_at(place).decode() or "nothing")
ctypes.memmove(place, sys.argv[1].encode(), len(sys.argv[1]))
"""


@pytest.fixture
def folder() -> Iterator[Path]:
    """The folder of a program. The name of a socket file in there may not be long."""
    with tempfile.TemporaryDirectory() as place:
        yield Path(place)


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    root = tmp_path / "checkout"
    for name in ("src/answers.py", "results/run.json", ".venv/bin/python", "mine/agent.py", "a.py"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(f"this is {name}")
    (root / "mine" / "out").mkdir()
    (root / "mine" / "out" / "plan.json").write_text("{}")
    return root


def within(room: Room, *command: str, where: Path | None = None) -> str:
    """What a command says in there."""
    done = subprocess.run(  # noqa: S603
        enclosed(command, room), capture_output=True, text=True, check=False, timeout=60, cwd=where
    )
    return (done.stdout + done.stderr).strip()


def test_of_a_hidden_folder_only_that_is_there_which_is_shown(folder: Path, checkout: Path) -> None:
    mine, secret = checkout / "mine", checkout / "mine" / "agent.py"
    room = Room(folder, hidden=(checkout, mine / "out", secret), shown=(mine, checkout / "a.py"))

    # A program starts where the benchmark was started, so it must not look below the cover.
    seen = within(room, "sh", "-c", "find . | sort; cat a.py mine/agent.py", where=checkout)

    assert seen.splitlines() == [
        ".", "./a.py", "./mine", "./mine/agent.py", "./mine/out", "this is a.py",
    ]  # fmt: skip


def test_nobody_can_hide_what_is_not_there_yet(folder: Path, checkout: Path) -> None:
    with pytest.raises(FileNotFoundError, match="later"):
        enclosed(["true"], Room(folder, hidden=(checkout, checkout / "later")))


def test_only_the_folder_of_a_program_outlives_its_room(folder: Path) -> None:
    mark = f"note-{os.getpid()}"
    places = [folder, Path(tempfile.gettempdir()), Path("/dev/shm")]  # noqa: S108
    said = within(Room(folder), "touch", *(str(place / mark) for place in places))

    assert said == ""
    assert [(place / mark).exists() for place in places] == [True, False, False]
    assert "Read-only" in within(Room(folder), "touch", str(Path.home() / mark))


def test_shared_memory_does_not_outlive_a_room(folder: Path) -> None:
    said = [within(Room(folder), sys.executable, "-c", SHARED, f"left by {it}") for it in "ab"]

    assert said == ["nothing", "nothing"]


def test_a_service_on_a_socket_file_does_not_answer(folder: Path) -> None:
    call = "import socket, sys; socket.socket(socket.AF_UNIX).connect(sys.argv[1])"
    with tempfile.TemporaryDirectory() as elsewhere, socket.socket(socket.AF_UNIX) as service:
        address = f"{elsewhere}/service.sock"
        service.bind(address)
        service.listen()
        subprocess.run([sys.executable, "-c", call, address], check=True)  # noqa: S603
        said = within(Room(folder), sys.executable, "-c", call, address)

    assert said.endswith("FileNotFoundError: [Errno 2] No such file or directory")


async def test_a_port_in_there_can_be_reached_from_outside(folder: Path) -> None:
    with listen() as free:
        port = free.getsockname()[1]
    room = Room(folder, ways_in=(port,))
    serve = (
        "import socket, sys; door = socket.create_server(('127.0.0.1', int(sys.argv[1])));"
        "print('ready', flush=True); door.accept()[0].sendall(b'hello from inside')"
    )
    command = enclosed([sys.executable, "-c", serve, str(port)], room)
    async with doors(room):
        inside = await asyncio.create_subprocess_exec(*command, stdout=asyncio.subprocess.PIPE)
        assert inside.stdout
        assert await asyncio.wait_for(inside.stdout.readline(), 30) == b"ready\n"
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        assert await asyncio.wait_for(reader.read(), 30) == b"hello from inside"
        writer.close()
        await inside.wait()


def test_a_command_needs_the_folders_it_names(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(checkout)
    monkeypatch.setattr(sys, "prefix", str(checkout / ".venv"))
    python = checkout / "tools" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.symlink_to(sys.executable)

    def named(*command: str) -> set[str]:
        hidden = [checkout, checkout / "mine" / "out"]
        return {str(it.relative_to(checkout)) for it in _named(command, hidden)}

    always = {".venv"}
    assert named("sh", "-c", "a script " * 400) == always
    # The environment that a Python belongs to lies around the link and not where it leads.
    assert named(str(python), "mine/agent.py") == always | {"tools", "mine"}
    assert named("sh", "a.py", "--config=mine/agent.py") == always | {"a.py", "mine"}
    # A folder with answers is not shown, although a word names it.
    assert named("sh", ".", str(checkout)) == always


@pytest.mark.parametrize("kind", ["pipe", "link", "folder", "too long"])
def test_what_is_no_report_is_not_read(tmp_path: Path, kind: str) -> None:
    report = tmp_path / "report.json"
    if kind == "pipe":
        os.mkfifo(report)
    elif kind == "link":
        report.symlink_to("/dev/zero")
    elif kind == "folder":
        report.mkdir()
    else:
        report.write_bytes(b" " * (LONGEST_REPORT + 1))

    with pytest.raises((ValueError, OSError)):
        _handed_in(report)


def test_a_program_does_not_have_to_leave_a_report(tmp_path: Path) -> None:
    assert _handed_in(tmp_path / "report.json") is None
    (tmp_path / "report.json").write_text('{"needs_candidate": ["City"]}')
    found = _handed_in(tmp_path / "report.json")
    assert found
    assert found.needs_candidate == ["City"]
