"""A PostgreSQL server for the tests: reached through a file, on no network, gone afterwards."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

# It only has to be fast. Nobody needs the data after a power failure.
SETTINGS = {
    "listen_addresses": "",
    "fsync": "off",
    "synchronous_commit": "off",
    "full_page_writes": "off",
    "shared_buffers": "32MB",
    "max_connections": "60",
}


def programs() -> Path | None:
    """Where the programs of PostgreSQL are. Debian and Ubuntu keep them off the search path."""
    if found := shutil.which("initdb"):
        return Path(found).resolve().parent
    versions = Path("/usr/lib/postgresql").glob("*/bin/initdb")
    return max((it.parent for it in versions), key=lambda it: int(it.parent.name), default=None)


def _call(*command: str | Path) -> None:
    done = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
    if done.returncode:
        raise RuntimeError(f"{command[0]}: {done.stdout}{done.stderr}")


@contextmanager
def server(tools: Path) -> Iterator[str]:
    """Gives the address of its first database."""
    # Short, because the path of a socket file may have 107 characters.
    with tempfile.TemporaryDirectory(prefix="pg-") as folder:
        data = Path(folder) / "data"
        _call(tools / "initdb", "-D", data, "-U", "postgres", "-A", "trust", "-E", "UTF8",
              "--locale=C", "--no-sync")  # fmt: skip
        settings = SETTINGS | {"unix_socket_directories": folder}
        lines = "".join(f"{name} = '{value}'\n" for name, value in settings.items())
        with (data / "postgresql.conf").open("a") as config:
            config.write(lines)
        log = Path(folder) / "log"
        _call(tools / "pg_ctl", "-D", data, "-l", log, "-w", "-s", "start")
        try:
            yield f"postgresql://postgres@/postgres?host={folder}"
        finally:
            _call(tools / "pg_ctl", "-D", data, "-m", "immediate", "-s", "stop")
