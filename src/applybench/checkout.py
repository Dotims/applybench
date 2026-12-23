"""What git knows about the folder this code lies in."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

PACKAGE = Path(__file__).parent


def ask(root: Path, *question: str) -> str:
    """What git says about this folder, or nothing when it is no checkout."""
    git = shutil.which("git")
    if git is None or not (root / ".git").exists():
        return ""
    command = [git, "--no-optional-locks", "-C", str(root), *question]
    said = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
    return said.stdout.strip()


def copies(package: Path = PACKAGE) -> list[Path]:
    """Every folder with this code or its history that git knows of."""
    root = package.parents[1]
    if not (root / "pyproject.toml").exists():
        return [package]
    trees = ask(root, "worktree", "list", "--porcelain").splitlines()
    found = [root, *(Path(it[9:]) for it in trees if it.startswith("worktree "))]
    if history := ask(root, "rev-parse", "--path-format=absolute", "--git-common-dir"):
        found.append(Path(history))
    return [it for it in dict.fromkeys(found) if it.exists()]
