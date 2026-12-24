"""A filler with hand-written label rules and no model, like a classic autofill extension."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import ClassVar

from pydantic import JsonValue

from applybench.agents.base import Context, Handback
from applybench.agents.dom import (
    Choice,
    Control,
    Place,
    next_step,
    place_of_form,
    scan,
    set_control,
    upload_file,
)

_YES = re.compile(r"^(yes|tak)$", re.I)
_NO = re.compile(r"^(no|nie)$", re.I)
_DECLINE = re.compile(r"prefer not|wish to answer|decline|wolę nie|nie chcę", re.I)
_DEMOGRAPHIC = re.compile(r"gender|płeć|disabilit|niepełnosprawn|age range|wiekow|ethnic", re.I)
_OPTIN = re.compile(r"future|talent pool|przyszłych|newsletter|marketing|handlow", re.I)
_REQUIRED_CONSENT = re.compile(
    r"this recruitment|this application|rekrutacji na stanowisko|tej rekrutacji", re.I
)
_APPLY = re.compile(r"apply|aplikuj", re.I)
_GUEST = re.compile(r"without an account|guest|bez konta|gość", re.I)
_AT_LEAST = re.compile(r"(?:at least|co najmniej) (\d+)", re.I)
_AUTHORISED = re.compile(r"authori[sz]ed|right to work|prawo do podjęcia|pozwolenie na pracę", re.I)

# The same patterns read the profile and the options, so an answer is found by what it means.
_LENGTHS = (
    ("now", re.compile(r"immediate|right away|od zaraz|natychmiast|bez okresu", re.I)),
    ("day", re.compile(r"(\d+)\s*(?:days?|dni|dzień)", re.I)),
    ("week", re.compile(r"(\d+)\s*(?:weeks?|tydzień|tygodni)", re.I)),
    ("month", re.compile(r"(\d+)\s*(?:months?|miesi)", re.I)),
)
_SOURCES = (
    ("board", re.compile(r"job (?:board|portal|site)|portal|ogłosze", re.I)),
    ("company", re.compile(r"company|career|strona firmy|strona pracodawcy", re.I)),
    ("person", re.compile(r"referral|employee|friend|colleague|poleceni|znajom", re.I)),
    ("social", re.compile(r"social|społeczno", re.I)),
)
_COUNTRIES = (
    ("united kingdom", "great britain", "uk", "wielka brytania", "zjednoczone królestwo"),
    ("united states", "united states of america", "usa", "us", "stany zjednoczone"),
    ("poland", "polska"),
    ("germany", "niemcy"),
    ("france", "francja"),
    ("spain", "hiszpania"),
    ("italy", "włochy"),
    ("netherlands", "the netherlands", "holandia", "niderlandy"),
    ("ireland", "irlandia"),
    ("ukraine", "ukraina"),
)

CONTACT_DETAILS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"first name|given name|^imię", re.I), "given_name"),
    (re.compile(r"last name|surname|family name|nazwisko", re.I), "family_name"),
    (re.compile(r"e-?mail", re.I), "email"),
    (re.compile(r"phone|mobile|contact number|telefon", re.I), "phone"),
    (re.compile(r"city|based|miasto|miejscowość", re.I), "city"),
    (re.compile(r"profile|profil", re.I), "profile"),
    (re.compile(r"website|portfolio|strona", re.I), "website"),
)


def _pick(options: list[Choice], pattern: re.Pattern[str]) -> str | None:
    return next((item["value"] for item in options if pattern.search(item["label"])), None)


def length(text: str) -> tuple[str, int] | None:
    for unit, pattern in _LENGTHS:
        found = pattern.search(text)
        if found:
            return unit, int(found.group(1)) if pattern.groups else 0
    return None


def source(text: str) -> str | None:
    return next((name for name, pattern in _SOURCES if pattern.search(text)), None)


def country(text: str) -> str | None:
    name = text.strip().casefold()
    return next((row[0] for row in _COUNTRIES if name in row), name or None)


def same[T](options: list[Choice], wanted: str, read: Callable[[str], T | None]) -> str | None:
    """The option that means the same as the wanted text."""
    meaning = read(wanted)
    if meaning is None:
        return None
    return next((item["value"] for item in options if read(item["label"]) == meaning), None)


class RulesAgent:
    name: ClassVar[str] = "rules"
    sees_answer_key: ClassVar[bool] = False

    def __init__(self) -> None:
        self.profile: dict[str, JsonValue] = {}

    def _text(self, label: str) -> str | None:
        address = self.profile.get("address")
        links = self.profile.get("links")
        known = {
            "given_name": self.profile.get("given_name"),
            "family_name": self.profile.get("family_name"),
            "email": self.profile.get("email"),
            "phone": self.profile.get("phone"),
            "city": address.get("city") if isinstance(address, dict) else None,
            "profile": links.get("profile") if isinstance(links, dict) else None,
            "website": links.get("website") if isinstance(links, dict) else None,
        }
        for pattern, key in CONTACT_DETAILS:
            if pattern.search(label):
                value = known[key]
                return str(value) if value else None
        return None

    def _years(self, label: str) -> int | None:
        years = self.profile.get("years_of_experience")
        if not isinstance(years, dict):
            return None
        for skill, value in years.items():
            if skill.casefold() in label.casefold() and isinstance(value, int):
                return value
        return None

    def _answer(self, control: Control) -> str | bool | None:
        label, options, kind = control["label"], control["options"], control["type"]
        profile = self.profile
        if _DEMOGRAPHIC.search(label):
            return _pick(options, _DECLINE)
        if kind == "checkbox":
            if _OPTIN.search(label):
                return False
            return True if _REQUIRED_CONSENT.search(label) else None
        if options:
            return self._choice(label, options)
        if kind == "date":
            start = profile.get("earliest_start_date")
            return str(start) if start and re.search(r"start|rozpocz|zacząć", label, re.I) else None
        if re.search(r"salary|wynagrodzeni|finansow", label, re.I):
            salary = profile.get("salary_expectation")
            if isinstance(salary, dict) and str(salary.get("currency")) in label:
                return str(salary.get("amount"))
            return None
        if re.search(r"years|lat", label, re.I):
            years = self._years(label)
            return None if years is None else str(years)
        return self._text(label) if kind != "textarea" else None

    def _choice(self, label: str, options: list[Choice]) -> str | None:
        profile = self.profile
        flag: JsonValue = None
        threshold = _AT_LEAST.search(label)
        if threshold:
            years = self._years(label)
            flag = None if years is None else years >= int(threshold.group(1))
        elif _AUTHORISED.search(label):
            authorization = profile.get("work_authorization")
            flag = authorization.get("authorized") if isinstance(authorization, dict) else None
        elif re.search(r"sponsor|wizow", label, re.I):
            flag = profile.get("needs_visa_sponsorship")
        if isinstance(flag, bool):
            return _pick(options, _YES if flag else _NO)

        if re.search(r"country|kraj", label, re.I):
            address = profile.get("address")
            home = address.get("country") if isinstance(address, dict) else None
            return same(options, str(home or ""), country)
        if re.search(r"notice|wypowiedzeni", label, re.I):
            return same(options, str(profile.get("notice_period", "")), length)
        if re.search(r"hear about|find this job|skąd wiesz|znaleźć", label, re.I):
            application = profile.get("application")
            via = application.get("found_via") if isinstance(application, dict) else None
            return same(options, str(via or ""), source)
        return None

    async def run(self, context: Context) -> Handback:
        page = context.page
        self.profile = context.brief.profile
        await page.goto(context.brief.start_url)
        async with page.expect_navigation():
            await page.get_by_role("link", name=_APPLY).first.click()
        guest = page.get_by_role("link", name=_GUEST)
        if await guest.count():
            async with page.expect_navigation():
                await guest.click()
        place = await place_of_form(page)
        gaps = await self._fill(context, place)
        while await next_step(place):
            gaps += await self._fill(context, place)
        return Handback(needs_candidate=gaps)

    async def _fill(self, context: Context, place: Place) -> list[str]:
        """Fills one page and returns the labels of the questions it has no answer to."""
        gaps: list[str] = []
        done: set[str] = set()
        # An answer can bring up another question, so the page is read again until nothing is new.
        while new := [item for item in await scan(place) if item["name"] not in done]:
            for control in new:
                done.add(control["name"])
                if control["visible"] and not await self._settle(context, place, control):
                    gaps.append(control["label"])
        return gaps

    async def _settle(self, context: Context, place: Place, control: Control) -> bool:
        """False when the question needs an answer that only the candidate can give."""
        label = control["label"]
        if control["type"] == "file":
            if re.search(r"\bCV\b|resume|życiorys", label, re.I):
                await upload_file(place, control["name"], str(context.resume_path))
            return True
        answer = self._answer(control)
        if answer is None:
            return control["type"] == "checkbox" or bool(_DEMOGRAPHIC.search(label))
        await set_control(place, control, answer)
        return True
