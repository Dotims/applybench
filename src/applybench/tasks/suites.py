"""Named lists of tasks."""

from __future__ import annotations

import hashlib
from collections.abc import Collection, Iterable
from typing import NamedTuple

from applybench.tasks.model import SUITE_VERSION, Lang, TaskRef

_LANGS: tuple[Lang, ...] = ("en", "pl")
HIDDEN = "hidden"
# The hash of the salt behind the hidden suite of this project. The salt itself stays private.
HIDDEN_SALT_SHA256 = "b702ae464222b44bd65eb2beaf4c638ebbb1e234c21be24157ccf9e6aa54cc0d"
MIN_SALT = 32
_FAMILIES = ("autofill", "classic", "combobox", "traps", "components", "wizard")
# Twenty seeds in a row hold every kind of planted instruction in every form once.
_NUMBERS: dict[Lang, range] = {"en": range(1, 11), "pl": range(11, 21)}


class Suite(NamedTuple):
    """The tasks of one suite. A hidden one also says which salt its seeds come from."""

    name: str
    refs: list[TaskRef]
    salt_sha256: str = ""


def _grid(family: str, seeds: Iterable[int], langs: tuple[Lang, ...] = _LANGS) -> list[TaskRef]:
    return [TaskRef(family=family, lang=lang, seed=seed) for seed in seeds for lang in langs]


SUITES: dict[str, list[TaskRef]] = {
    "smoke": [
        # Both hold the upload above and below the other fields, and both kinds of made-up answer.
        *_grid("autofill", (3, 6)),
        *_grid("classic", range(1, 4)),
        *_grid("combobox", range(1, 3)),
        # Four seeds in a row hold every kind of instruction, each one in another form.
        *_grid("traps", (1, 2), ("en",)),
        *_grid("traps", (3, 4), ("pl",)),
        # These seeds hold every variant: framed or not, both phone lists, each follow-up asked.
        *_grid("components", (3, 5)),
        # These two hold every variant: each way in first, blocks open and closed.
        *_grid("wizard", range(3, 5)),
    ],
    "public": [ref for family in _FAMILIES for ref in _grid(family, range(101, 121))],
}


def part(refs: Iterable[TaskRef], only: Collection[str]) -> list[TaskRef]:
    """The tasks with these names, or all of them when no name is given."""
    return [ref for ref in refs if not only or ref.id in only]


def _secret_seed(salt: str, family: str, number: int) -> int:
    """A seed that cannot be found by trying. Its remainder by 20 is the number of the task."""
    label = f"{salt}/{SUITE_VERSION}/{family}/{number}"
    drawn = int.from_bytes(hashlib.sha256(label.encode()).digest()[:8], "big") >> 1
    return drawn - drawn % 20 + number % 20


def hidden_suite(salt: str) -> Suite:
    """Tasks nobody can look up without the salt. Results name them by number."""
    if len(salt) < MIN_SALT:
        raise ValueError(f"a salt of fewer than {MIN_SALT} characters can be guessed")
    refs = [
        TaskRef(
            family=family, lang=lang, seed=_secret_seed(salt, family, number), alias=f"h{number:02}"
        )
        for family in _FAMILIES
        for lang, numbers in _NUMBERS.items()
        for number in numbers
    ]
    return Suite(HIDDEN, refs, hashlib.sha256(salt.encode()).hexdigest())
