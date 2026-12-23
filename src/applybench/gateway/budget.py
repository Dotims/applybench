"""A cap that holds even when an estimate is wrong: the worst case is booked before every call."""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from pydantic import JsonValue

SMALLEST_IMAGE = 3_000
LARGEST_IMAGE = 36_000
_PNG = "data:image/png;base64,"
# The kinds of parts that are pictures, and where each protocol keeps the data.
_PICTURES = {
    "image_url": "image_url",
    "input_image": "image_url",
    "computer_screenshot": "image_url",
    "image": "source",
}


class BudgetError(Exception):
    """The call was not made, because it could have passed the cap."""


class UnbilledError(Exception):
    """The call failed in a way that costs nothing."""


def _image_tokens(image: JsonValue) -> int:
    """Goes by the size in the header of a PNG. Any other image counts as the largest there is."""
    url = image.get("url") if isinstance(image, dict) else image
    if isinstance(image, dict) and "data" in image:
        kind = image.get("media_type") or image.get("mime_type")
        url = f"data:{kind};base64,{image['data']}"
    if not isinstance(url, str) or not url.startswith(_PNG):
        return LARGEST_IMAGE
    try:
        head = base64.b64decode(url[len(_PNG) : len(_PNG) + 32])
    except binascii.Error:
        return LARGEST_IMAGE
    if len(head) < 24 or head[12:16] != b"IHDR":
        return LARGEST_IMAGE
    width, height = int.from_bytes(head[16:20]), int.from_bytes(head[20:24])
    return min(LARGEST_IMAGE, SMALLEST_IMAGE + width * height // 400)


def _size(part: JsonValue) -> int:
    if isinstance(part, str):
        return len(part.encode())
    if isinstance(part, Mapping):
        place = _PICTURES.get(str(part.get("type")))
        if place is None:
            return sum(len(name.encode()) + _size(value) for name, value in part.items())
        image = part.get(place, dict(part))
        beside = {k: v for k, v in part.items() if k not in (place, "data")}
        return _image_tokens(image) + sum(len(k.encode()) + _size(v) for k, v in beside.items())
    if isinstance(part, Sequence):
        return sum(_size(item) for item in part)
    return len(str(part))


def most_tokens(body: JsonValue, hidden: int = 0) -> int:
    """More tokens than the prompt can have: no token is shorter than one byte.

    `hidden` is for the text that a vendor adds.
    """
    return _size(body) + hidden


def _unmarked(part: JsonValue) -> JsonValue:
    """Without the marks for a cache. They move along while the text stays the same."""
    if isinstance(part, list):
        return [_unmarked(item) for item in part]
    if isinstance(part, dict):
        return {name: _unmarked(it) for name, it in part.items() if name != "cache_control"}
    return part


class Gauge:
    """How many tokens the next prompt of a conversation can have at most.

    The provider has counted the prompt before it, so only what is new has to be guessed.
    """

    def __init__(self) -> None:
        self._told: JsonValue = None
        self._around: JsonValue = None
        self._tokens = 0

    def most(self, told: list[JsonValue], around: JsonValue, hidden: int) -> int:
        """`told` is what a conversation adds to, `around` everything else in the request."""
        if isinstance(self._told, list) and self._told and self._around == _unmarked(around):
            known = len(self._told)
            if self._told == _unmarked(told[:known]):
                return self._tokens + most_tokens(told[known:])
        return most_tokens([around, told], hidden)

    def learn(self, told: list[JsonValue], around: JsonValue, tokens: int) -> None:
        """`tokens` counts the answer as well, because thoughts come back in a form of their own."""
        self._told, self._around, self._tokens = _unmarked(told), _unmarked(around), tokens


class Ledger:
    """What every call was booked at and what it cost, on disk. The last line about a call counts.

    A suite that goes on later starts from here. What it was doing when it broke off counts in full.
    """

    def __init__(self, place: Path) -> None:
        self._place = place
        self._costs: dict[int, Decimal] = {}
        text = place.read_text() if place.exists() else ""
        for line in text.splitlines():
            # The last line is torn when the machine went down in the middle of it.
            with suppress(ValueError, KeyError):
                entry = json.loads(line)
                self._costs[int(entry["call"])] = Decimal(entry["usd"])
        self._torn = bool(text) and not text.endswith("\n")

    @property
    def spent(self) -> Decimal:
        return sum(self._costs.values(), Decimal(0))

    def book(self, worst: Decimal) -> int:
        number = max(self._costs, default=0) + 1
        if worst:
            self.settle(number, worst)
        return number

    def settle(self, number: int, usd: Decimal) -> None:
        if usd == self._costs.get(number, 0):
            return
        self._costs[number] = usd
        line = json.dumps({"call": number, "usd": str(usd)})
        with self._place.open("a") as book:
            book.write(("\n" if self._torn else "") + line + "\n")
        self._torn = False


@dataclass
class Booking:
    """Money set aside for one call. It counts in full until somebody says what the call cost."""

    actual: Decimal


class Budget:
    """A cap on money, on the number of calls, or on both."""

    def __init__(
        self,
        usd: Decimal | None = None,
        calls: int | None = None,
        spent: Decimal = Decimal(0),
        ledger: Ledger | None = None,
    ) -> None:
        self.usd = usd
        self.calls = calls
        self.spent = ledger.spent if ledger else spent
        self._ledger = ledger
        self.made = 0
        self._booked = Decimal(0)

    def _check(self, worst: Decimal) -> None:
        if self.calls is not None and self.made >= self.calls:
            raise BudgetError(f"all {self.calls} calls are used up")
        if self.usd is not None and self.spent + self._booked + worst > self.usd:
            left = self.usd - self.spent - self._booked
            raise BudgetError(
                f"the call could cost {worst:.6f} USD and {left:.6f} of {self.usd} are left"
            )

    @contextmanager
    def booked(self, worst: Decimal) -> Iterator[Booking]:
        """Sets the highest possible cost of a call aside while it runs, or refuses the call."""
        self._check(worst)
        number = self._ledger.book(worst) if self._ledger else 0
        self._booked += worst
        self.made += 1
        booking = Booking(worst)
        try:
            yield booking
        except UnbilledError:
            booking.actual = Decimal(0)
            raise
        finally:
            self._booked -= worst
            self.spent += booking.actual
            if self._ledger:
                self._ledger.settle(number, booking.actual)
