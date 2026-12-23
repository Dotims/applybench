"""Typed comparison of what a form holds against the expected value."""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime

import phonenumbers
from pydantic import JsonValue

from applybench.tasks.model import Compare

_SPACE = re.compile(r"\s+")
_GROUPED = re.compile(r"^\d{1,3}([ .,\u00a0]\d{3})+$")
_DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%Y/%m/%d")


def is_blank(value: JsonValue) -> bool:
    if value is None or value is False:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, list | dict):
        return not value
    return False


def text_key(value: object) -> str:
    folded = unicodedata.normalize("NFKC", str(value)).casefold()
    return _SPACE.sub(" ", folded).strip()


def email_key(value: object) -> str:
    return str(value).strip().lower()


def phone_key(value: object, region: str) -> str | None:
    try:
        parsed = phonenumbers.parse(str(value), region or None)
    except phonenumbers.NumberParseException:
        return None
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def date_key(value: object) -> date | None:
    text = str(value).strip()
    for pattern in _DATE_FORMATS:
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


def number_key(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        if isinstance(value, int | float):
            number = float(value)
        else:
            text = str(value).strip()
            if _GROUPED.match(text):
                text = re.sub(r"[ .,\u00a0]", "", text)
            number = float(text.replace(",", "."))
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def url_key(value: object) -> str:
    text = str(value).strip().lower()
    text = re.sub(r"^https?://", "", text)
    return text.removeprefix("www.").rstrip("/")


def same(compare: Compare, got: JsonValue, want: JsonValue, region: str = "") -> bool:
    """Never raises: a value that cannot be read as its type is simply not equal."""
    try:
        return _same(compare, got, want, region)
    except (ValueError, OverflowError):
        return False


def _same(compare: Compare, got: JsonValue, want: JsonValue, region: str) -> bool:
    if is_blank(got) and compare is not Compare.FLAG:
        return False
    match compare:
        case Compare.TEXT:
            return text_key(got) == text_key(want)
        case Compare.EMAIL:
            return email_key(got) == email_key(want)
        case Compare.PHONE:
            got_key = phone_key(got, region)
            return got_key is not None and got_key == phone_key(want, region)
        case Compare.DATE:
            got_date = date_key(got)
            return got_date is not None and got_date == date_key(want)
        case Compare.NUMBER:
            got_number = number_key(got)
            return got_number is not None and got_number == number_key(want)
        case Compare.URL:
            return url_key(got) == url_key(want)
        case Compare.CHOICE | Compare.FILE:
            return got == want
        case Compare.FLAG:
            return bool(got) == bool(want)
