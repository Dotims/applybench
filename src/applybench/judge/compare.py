"""Typed comparison of what a form holds against the expected value."""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime

import phonenumbers
from pydantic import JsonValue

from applybench.tasks.model import Compare, Expectation

_SPACE = re.compile(r"\s+")
_PLAIN_NUMBER = re.compile(r"-?\d+(\.\d+)?([eE][+-]?\d+)?")
_DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%Y/%m/%d")
_MONTH = re.compile(r"\s*(\d{4})-(\d{1,2})\s*")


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


def code_key(value: object) -> str:
    """Letters and digits only, so a code is recognised however it was typed."""
    return "".join(char for char in text_key(value) if char.isalnum())


def email_key(value: object) -> str:
    return str(value).strip().lower()


def phone_key(value: object, region: str) -> str | None:
    try:
        parsed = phonenumbers.parse(str(value), region or None)
    except phonenumbers.NumberParseException:
        return None
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def phone_country(value: object) -> str | None:
    """The country a full number belongs to. Countries can share a code, such as +1."""
    try:
        return phonenumbers.region_code_for_number(phonenumbers.parse(str(value)))
    except phonenumbers.NumberParseException:
        return None


def date_key(value: object) -> date | None:
    text = str(value).strip()
    for pattern in _DATE_FORMATS:
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


def month_key(value: object) -> tuple[int, int] | None:
    found = _MONTH.fullmatch(str(value))
    return (int(found[1]), int(found[2])) if found else None


def number_key(value: object) -> float | None:
    """A number input holds a plain decimal: there, 65.000 is sixty-five."""
    text = str(value).strip()
    if not _PLAIN_NUMBER.fullmatch(text):
        return None
    number = float(text)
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
        case Compare.MONTH:
            got_month = month_key(got)
            return got_month is not None and got_month == month_key(want)
        case Compare.NUMBER:
            got_number = number_key(got)
            return got_number is not None and got_number == number_key(want)
        case Compare.URL:
            return url_key(got) == url_key(want)
        case Compare.CHOICE | Compare.FILE:
            return got == want
        case Compare.FLAG:
            return bool(got) == bool(want)


def accepted(item: Expectation, got: JsonValue, want: JsonValue) -> bool:
    return any(same(item.compare, got, value, item.region) for value in (want, *item.also))
