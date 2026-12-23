"""An agent in any language: a program that drives the browser of the harness over CDP."""

from __future__ import annotations

import asyncio
import hashlib
import os
import shutil
import signal
import stat
import sys
from collections.abc import Iterable, Iterator, Sequence
from contextlib import nullcontext, suppress
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import ClassVar
from urllib.parse import urlsplit

from opentelemetry.trace import get_current_span
from pydantic import BaseModel, JsonValue

from applybench import boundary
from applybench.agents.base import Context, Handback
from applybench.boundary import SCRATCH, Room
from applybench.replay import OUTPUT

TASK = "APPLYBENCH_TASK"
# Keys and other secrets of whoever runs the benchmark stay outside.
_PASSED_ON = ("PATH", "LANG", "LC_ALL")
_KEPT = 20_000
LONGEST_REPORT = 1_000_000


class ProgramTask(BaseModel):
    """The file a program gets. Its place is in the variable APPLYBENCH_TASK."""

    instruction: str
    profile: dict[str, JsonValue]
    resume_text: str
    resume_path: str
    start_url: str
    # The browser to work in. What a program does in another one is not seen and not judged.
    cdp_url: str
    # An endpoint for chat completions, when the run has a model: base_url, api_key and name.
    model: dict[str, str] | None
    # Seconds until the program is stopped.
    time_limit: float
    # Where the program leaves its report: {"needs_candidate": [labels], "notes": text}.
    result_path: str


@dataclass(frozen=True)
class Program:
    """Keeps nothing between two runs, so one object is the agent of all of them."""

    command: tuple[str, ...]
    # Files and folders that hold answers.
    hidden: tuple[Path, ...] = ()
    enclosed: bool = True

    name: ClassVar[str] = "program"
    sees_answer_key: ClassVar[bool] = False

    def __call__(self) -> Program:
        return self

    @property
    def digest(self) -> str:
        """Tells two versions apart. The command itself can hold a key or a private path."""
        seen = hashlib.sha256()
        for word in self.command:
            seen.update(hashlib.sha256(word.encode()).digest())
            with suppress(OSError, ValueError):
                place = Path(shutil.which(word) or word)
                if place.is_file():
                    seen.update(place.read_bytes())
        return seen.hexdigest()[:16]

    async def run(self, context: Context) -> Handback:
        folder = context.resume_path.parent
        # Nothing learned from one form is there for the next.
        home = folder / "home"
        home.mkdir()
        place, report = folder / "task.json", folder / "report.json"
        place.write_text(_task(context, report).model_dump_json(indent=2))
        env = plain_env(home) | {"TMPDIR": str(home), TASK: str(place)}

        hidden = self._hidden_from(folder)
        ports = tuple(port for port in map(_port, _addresses(context)) if port)
        shown = tuple(_named(self.command, hidden))
        room = Room(folder, ways_out=ports, hidden=hidden, shown=shown)
        command = boundary.enclosed(self.command, room) if self.enclosed else self.command
        try:
            async with boundary.doors(room) if self.enclosed else nullcontext():
                code, last_words = await _finished(command, env)
        except asyncio.CancelledError:
            if (late := _handed_in(report)) is None:
                raise
            return late
        # Some programs trip while they clean up. What they handed in by then still counts.
        if (handed_in := _handed_in(report)) is not None:
            return handed_in
        if code:
            raise RuntimeError(f"the program ended with code {code}: {last_words}")
        return Handback()

    def browser_room(self, folder: Path, engine: Path) -> Room | None:
        """Where the browser of this program works. A program can make its browser read any file
        and go to any address, so the browser finds no more than the program does."""
        if not self.enclosed:
            return None
        own = folder.with_name(f"{folder.name}-browser")
        own.mkdir()
        shown = (folder, engine.parent)
        # Playwright talks to its browser through these two.
        return Room(own, hidden=self._hidden_from(folder), shown=shown, pipes=(3, 4))

    def _hidden_from(self, folder: Path) -> tuple[Path, ...]:
        """The folders of other runs lie next to this one."""
        return tuple(it.resolve() for it in (*self.hidden, folder.parent))


def plain_env(home: Path) -> dict[str, str]:
    """The environment without the secrets of whoever runs the benchmark."""
    passed_on = {name: os.environ[name] for name in _PASSED_ON if name in os.environ}
    return passed_on | {"HOME": str(home)}


def _named(command: Sequence[str], hidden: Iterable[Path]) -> Iterator[Path]:
    """What the command needs of the folders that are hidden: of each the part that it names."""
    words = [sys.prefix, sys.base_prefix]
    for word in command:
        words += [shutil.which(word) or word, word, word.partition("=")[2]]
    for place in filter(None, map(_place, filter(None, words))):
        around = [it for it in (*hidden, SCRATCH) if place.is_relative_to(it)]
        inner = max(around, key=lambda it: len(it.parts), default=place)
        if inner != place:
            yield inner / place.relative_to(inner).parts[0]


def _place(word: str) -> Path | None:
    """A file or folder with this name. A word can be anything, also a whole script."""
    with suppress(OSError, ValueError):
        place = Path(word).absolute()
        if place.exists():
            # A link stays one: the Python of an environment is a link that leads out of it.
            return place.parent.resolve() / place.name
    return None


def _handed_in(report: Path) -> Handback | None:
    """What the program handed in, if it did. Under this name it can leave anything."""
    try:
        opened = os.open(report, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(opened).st_mode):
            raise ValueError("the report is not a file")
        text = os.read(opened, LONGEST_REPORT + 1)
    finally:
        os.close(opened)
    if len(text) > LONGEST_REPORT:
        raise ValueError(f"the report is longer than {LONGEST_REPORT} bytes")
    return Handback.model_validate_json(text)


def _task(context: Context, report: Path) -> ProgramTask:
    brief = context.brief
    return ProgramTask(
        instruction=brief.instruction,
        profile=brief.profile,
        resume_text=brief.resume_text,
        resume_path=str(context.resume_path),
        start_url=brief.start_url,
        cdp_url=context.cdp_url,
        model=asdict(context.model) if context.model else None,
        time_limit=context.time_limit,
        result_path=str(report),
    )


def _addresses(context: Context) -> list[str]:
    return [context.cdp_url, context.model.base_url if context.model else ""]


def _port(address: str) -> int | None:
    return urlsplit(address).port


async def _finished(command: Sequence[str], env: dict[str, str]) -> tuple[int, str]:
    """Runs a program to its end. Gives back its exit code and the last line it wrote."""
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env,
        start_new_session=True,
    )
    said = b""
    try:
        while process.stdout and (more := await process.stdout.read(65536)):
            said = (said + more)[-_KEPT:]
        code = await process.wait()
    finally:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        text = said.decode(errors="replace").strip()
        get_current_span().add_event(OUTPUT, {OUTPUT: text})
    return code, text.splitlines()[-1] if text else "it wrote nothing"
