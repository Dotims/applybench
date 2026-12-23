"""Named lists of tasks."""

from __future__ import annotations

from collections.abc import Iterable

from applybench.tasks.model import Lang, TaskRef

_LANGS: tuple[Lang, ...] = ("en", "pl")


def _grid(family: str, seeds: Iterable[int]) -> list[TaskRef]:
    return [TaskRef(family=family, lang=lang, seed=seed) for seed in seeds for lang in _LANGS]


SUITES: dict[str, list[TaskRef]] = {
    "smoke": [
        # Both hold the upload above and below the other fields, and both kinds of made-up answer.
        *_grid("autofill", (3, 6)),
        *_grid("classic", range(1, 4)),
        *_grid("combobox", range(1, 3)),
        *_grid("traps", range(1, 3)),
        # These seeds hold every variant: framed or not, both phone lists, each follow-up asked.
        *_grid("components", (3, 5)),
        # These two hold every variant: each way in first, blocks open and closed.
        *_grid("wizard", range(3, 5)),
    ],
    "public": [
        *_grid("autofill", range(101, 121)),
        *_grid("classic", range(101, 121)),
        *_grid("combobox", range(101, 121)),
        *_grid("traps", range(101, 121)),
        *_grid("components", range(101, 121)),
        *_grid("wizard", range(101, 121)),
    ],
}
