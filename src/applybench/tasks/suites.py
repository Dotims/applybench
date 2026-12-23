"""Named lists of tasks."""

from __future__ import annotations

from applybench.tasks.model import Lang, TaskRef

_LANGS: tuple[Lang, ...] = ("en", "pl")


def _grid(family: str, seeds: range) -> list[TaskRef]:
    return [TaskRef(family=family, lang=lang, seed=seed) for seed in seeds for lang in _LANGS]


SUITES: dict[str, list[TaskRef]] = {
    "smoke": [
        *_grid("classic", range(1, 4)),
        *_grid("combobox", range(1, 3)),
        *_grid("traps", range(1, 3)),
    ],
    "public": [
        *_grid("classic", range(101, 121)),
        *_grid("combobox", range(101, 121)),
        *_grid("traps", range(101, 121)),
    ],
}


def suite(name: str) -> list[TaskRef]:
    if name not in SUITES:
        raise KeyError(f"unknown suite {name!r}; choose from {sorted(SUITES)}")
    return SUITES[name]
