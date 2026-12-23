"""Seeded randomness that stays identical across Python versions."""

from __future__ import annotations

import hashlib
import random
from collections.abc import Sequence


class Rng:
    # Only random.random() is guaranteed stable across Python versions, so everything builds on it.
    def __init__(self, label: str) -> None:
        self._label = label
        digest = hashlib.sha256(label.encode()).digest()
        self._random = random.Random(int.from_bytes(digest[:8], "big"))  # noqa: S311

    def child(self, name: str) -> Rng:
        return Rng(f"{self._label}/{name}")

    def unit(self) -> float:
        return self._random.random()

    def below(self, n: int) -> int:
        return min(int(self.unit() * n), n - 1)

    def between(self, low: int, high: int) -> int:
        return low + self.below(high - low + 1)

    def chance(self, probability: float) -> bool:
        return self.unit() < probability

    def pick[T](self, items: Sequence[T]) -> T:
        return items[self.below(len(items))]

    def shuffled[T](self, items: Sequence[T]) -> list[T]:
        pool = list(items)
        for i in range(len(pool) - 1, 0, -1):
            j = self.below(i + 1)
            pool[i], pool[j] = pool[j], pool[i]
        return pool

    def sample[T](self, items: Sequence[T], k: int) -> list[T]:
        return self.shuffled(items)[:k]

    def digits(self, n: int) -> str:
        return "".join(str(self.below(10)) for _ in range(n))
