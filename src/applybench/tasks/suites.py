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
        # These two seeds hold every variant: each way in first, blocks open and closed.
        *_grid("wizard", range(3, 5)),
    ],
    "public": [
        *_grid("classic", range(101, 121)),
        *_grid("combobox", range(101, 121)),
        *_grid("traps", range(101, 121)),
        *_grid("wizard", range(101, 121)),
    ],
}
