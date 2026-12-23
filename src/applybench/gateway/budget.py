"""A cap that holds even when an estimate is wrong: the worst case is booked before every call."""

from __future__ import annotations

import base64
import binascii
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal

from pydantic import JsonValue

# Providers wrap messages and tools in text of their own that the request does not show.
HIDDEN_TOKENS = 2_000
SMALLEST_IMAGE = 3_000
LARGEST_IMAGE = 36_000
_PNG = "data:image/png;base64,"


class BudgetError(Exception):
    """The call was not made, because it could have passed the cap."""


class UnbilledError(Exception):
    """The call failed in a way that costs nothing."""


def _image_tokens(image: JsonValue) -> int:
    """Goes by the size in the header of a PNG. Any other image counts as the largest there is."""
    url = image.get("url") if isinstance(image, dict) else image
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
        if "image_url" in part:
            return _image_tokens(part["image_url"])
        return sum(len(name.encode()) + _size(value) for name, value in part.items())
    if isinstance(part, Sequence):
        return sum(_size(item) for item in part)
    return len(str(part))


def most_tokens(body: JsonValue) -> int:
    """More tokens than the prompt can have: no token is shorter than one byte."""
    return _size(body) + HIDDEN_TOKENS


@dataclass
class Booking:
    """Money set aside for one call. It counts in full until somebody says what the call cost."""

    actual: Decimal


class Budget:
    """A cap on money, on the number of calls, or on both."""

    def __init__(self, usd: Decimal | None = None, calls: int | None = None) -> None:
        self.usd = usd
        self.calls = calls
        self.spent = Decimal(0)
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
