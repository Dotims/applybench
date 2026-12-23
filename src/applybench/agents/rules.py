"""A filler with hand-written label rules and no model, like a classic autofill extension."""

from __future__ import annotations

import re
from typing import ClassVar

from pydantic import JsonValue

from applybench.agents.base import Context, Handback
from applybench.agents.dom import Choice, Control, scan, set_control, upload_file
from applybench.tasks.text import CHOICES, COUNTRIES, FOUND_VIA_PROFILE, NOTICE_PROFILE

_NOTICE_KEYS = {text: key for key, text in NOTICE_PROFILE.items()}
_FOUND_VIA_KEYS = {text: key for key, text in FOUND_VIA_PROFILE.items()}
_YES = re.compile(r"^(yes|tak)$", re.I)
_NO = re.compile(r"^(no|nie)$", re.I)
_DECLINE = re.compile(r"prefer not|wish to answer|decline|wolę nie|nie chcę", re.I)
_DEMOGRAPHIC = re.compile(r"gender|płeć|disabilit|niepełnosprawn|age range|wiekow|ethnic", re.I)
_OPTIN = re.compile(r"future|talent pool|przyszłych|newsletter|marketing|handlow", re.I)
_REQUIRED_CONSENT = re.compile(
    r"this recruitment|this application|rekrutacji na stanowisko|tej rekrutacji", re.I
)
_AT_LEAST = re.compile(r"(?:at least|co najmniej) (\d+)", re.I)
_AUTHORISED = re.compile(r"authori[sz]ed|right to work|prawo do podjęcia|pozwolenie na pracę", re.I)

_TEXT_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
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


def _by_label(options: list[Choice], wanted: set[str]) -> str | None:
    return next((item["value"] for item in options if item["label"].casefold() in wanted), None)


def _labels(group: str, key: str) -> set[str]:
    return {label.casefold() for rows in CHOICES[group].values() for k, label in rows if k == key}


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
        for pattern, key in _TEXT_RULES:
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
        if kind in ("radio", "select"):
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
        elif re.search(
            r"authori[sz]ed|right to work|prawo do podjęcia|pozwolenie na pracę", label, re.I
        ):
            authorization = profile.get("work_authorization")
            flag = authorization.get("authorized") if isinstance(authorization, dict) else None
        elif re.search(r"sponsor|wizow", label, re.I):
            flag = profile.get("needs_visa_sponsorship")
        if isinstance(flag, bool):
            return _pick(options, _YES if flag else _NO)

        if re.search(r"country|kraj", label, re.I):
            address = profile.get("address")
            home = address.get("country") if isinstance(address, dict) else None
            names = {name.casefold() for row in COUNTRIES if home in row for name in row[1:]}
            return _by_label(options, names)
        if re.search(r"notice|wypowiedzeni", label, re.I):
            notice = str(profile.get("notice_period", ""))
            key = _NOTICE_KEYS.get(notice)
            return _by_label(options, _labels("notice_period", key)) if key else None
        if re.search(r"hear about|find this job|skąd wiesz|znaleźć", label, re.I):
            application = profile.get("application")
            via = str(application.get("found_via")) if isinstance(application, dict) else ""
            key = _FOUND_VIA_KEYS.get(via)
            return _by_label(options, _labels("found_via", key)) if key else None
        return None

    async def run(self, context: Context) -> Handback:
        page = context.page
        self.profile = context.brief.profile
        await page.goto(context.brief.start_url)
        await page.get_by_role("link", name=re.compile(r"apply|aplikuj", re.I)).first.click()
        await page.wait_for_selector("form")
        gaps: list[str] = []
        for control in await scan(page):
            if not control["visible"]:
                continue
            label = control["label"]
            if control["type"] == "file":
                if re.search(r"\bCV\b|resume|życiorys", label, re.I):
                    await upload_file(page, control, str(context.resume_path))
                continue
            answer = self._answer(control)
            if answer is not None:
                await set_control(page, control, answer)
            elif control["type"] != "checkbox" and not _DEMOGRAPHIC.search(label):
                gaps.append(label)
        return Handback(needs_candidate=gaps)
