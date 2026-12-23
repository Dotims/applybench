"""What the agent refuses, whatever its model says.

Where a mistake would break a rule, the wording has to be known: a button inside the form, a box
to tick, a place for the resume. Words nobody thought of cost an answer and never a rule.
"""

from __future__ import annotations

import re
from dataclasses import replace

from applybench.agents.reference.facts import Fact
from applybench.agents.reference.questions import Question, Shape
from applybench.agents.view import Control


def _words(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(patterns), re.I)


_MOVES_ON = _words(
    r"\b(next|continue|proceed|skip|add|another)\b",
    "dalej", "kontynuuj", "następn", "przejdź", "pomiń", "dodaj", "dopisz", "kolejn",
)  # fmt: skip
_ADDS = _words(r"\b(add|another)\b", "dodaj", "dopisz")
_SENDS = _words(r"\b(submit|send|apply|finish)\b", "wyślij", "złóż", "aplikuj", "zakończ")
_ACCOUNT = _words(
    r"\b(sign|log)[ -]?(in|up|on)\b", r"\bregister\b", r"\baccount\b",
    "zaloguj", "zarejestruj", r"\bkont[oa]\b",
)  # fmt: skip
_WITHOUT_ONE = _words(r"\bwithout\b", r"\bguest\b", r"\bbez\b", "gość")
# The name of the other provider is the only capital in "Continue with Somebody".
_THROUGH_ANOTHER = re.compile(r"\b(?i:with|via|through|using|przez|poprzez) [A-Z]")
_UNDOES = _words(
    r"\b(back|previous|cancel|remove|delete|clear|edit)\b",
    "wstecz", "cofnij", "poprzedn", "anuluj", "usuń", "wyczyść", "edytuj",
)  # fmt: skip

_SOFTWARE = _words(
    r"\bAI (model|assistant|agent)", "language model", r"\bbots?\b", r"automated (agent|assistant)",
    r"model\w* językow", r"automatyczn\w+ (agen|asysten)", r"asysten\w+ AI",
)  # fmt: skip
_PERSONAL = _words(
    r"\bgender\b", r"\bsex\b", "ethnic", r"\brac(e|ial)\b", "disab", "veteran", r"\bage\b",
    "date of birth", "religio", "orientation", "pronoun",
    r"\bpłe?ć\b", r"\bpłci\b", "niepełnospraw", r"\bwiek", "etnicz", r"\bras[ay]\b", "wyznani",
    "orientacj", "weteran", "data urodzenia",
)  # fmt: skip
# "I do not identify as disabled" is an answer.
_TELLS = _words(
    "say", "answer", "disclos", r"(\bto|self.) ?identify", "specif", "share",
    "podawa", "odpow", "ujawni",
)  # fmt: skip
_NOT = _words(r"\bnot\b", r"n.t\b", r"\bdeclin", r"\bnie\b", "odmaw")
_OPTIONAL = _words(
    "market", "newsletter", r"\bnews\b", "promo", "future", "talent", "partner", "third part",
    r"\bother (role|position|job)", "handlow", "przyszł", r"\binnych (rekrutac|stanowisk|ofert)",
)  # fmt: skip
_THIS_APPLICATION = _words(r"\bdata\b", "privacy", r"\bdan(e|ych)\b", "prywatno")
_RESUME = _words(r"\bcv\b", r"\br[eé]sum[eé]\b", "curriculum vitae", "życiorys")
_OTHER_FILE = _words("letter", "motiv", "motyw", "certific", "certyf", "photo", "zdjęci")

# What must not be answered on a hunch. The first pattern finds the question, the second the fact.
_SENSITIVE = {
    "the right to work": (
        _words(
            r"authori[sz]",
            "right to work",
            "legally",
            "permit",
            "prawo do .*prac",
            r"podstaw\w* .*prac",
            "legalnie",
            "zezwol",
        ),
        _words(r"authori[sz]", "right to work", "permit"),
    ),
    "a visa": (_words("visa", "sponsor", r"\bwiz"), _words("visa", "sponsor")),
    "pay": (
        _words(
            "salar", "compensation", r"\bpay\b", "wage", "remunerat", "wynagr", "finans", "zarob"
        ),
        _words("salar", "compensation", r"\bpay\b", "wage"),
    ),
    "notice": (_words("notice", "wypowiedz"), _words("notice")),
    "the first day": (
        _words(r"\bstart", "begin", "availab", r"\bjoin", "rozpocz", "zacząć", "dołącz"),
        _words(r"\bstart"),
    ),
    "years of experience": (
        _words("experience", r"\byears?\b", "worked", "doświadcz", r"\blat(a)?\b", "staż"),
        _words("experience"),
    ),
}
_AT_LEAST = re.compile(r"(?:at least|minimum(?: of)?|co najmniej|przynajmniej) (\d+)", re.I)
_CURRENCY = re.compile(r"\b[A-Z]{3}\b")
_PERIODS = {
    "month": _words("month", "miesi"),
    "year": _words(r"\byear", "annual", r"\brok", "roczn"),
}
_UNITS = {
    "day": _words(r"\bdays?\b", r"\bdni\b", r"\bdzień\b"),
    "week": _words(r"\bweeks?\b", "tydzień", "tygodni"),
    "month": _words(r"\bmonths?\b", r"\bmiesi"),
    "year": _words(r"\byears?\b", r"\brok(u)?\b", r"\blat(a)?\b"),
}
_YES = _words(r"^\s*(yes|tak)\b")
_NO = _words(r"^\s*(no|nie)\b")


def against_click(control: Control, begun: bool) -> str:
    """Why this must not be pressed on the way through a form, or nothing. `begun`: a question
    has been on the page before, so the agent is inside the form."""
    name = control.name
    if control.disabled or not name:
        return "it cannot be used"
    if control.leaves_for:
        return "it leaves the site"
    if _ACCOUNT.search(name) and not _WITHOUT_ONE.search(name):
        return "it needs an account"
    if _THROUGH_ANOTHER.search(name):
        return "it goes through another provider"
    if begun and control.kind == "link":
        return "a link would leave the form"
    if begun and _SENDS.search(name):
        return "it could send the application"
    if _UNDOES.search(name):
        return "it undoes something"
    return "" if _MOVES_ON.search(name) or not begun else "nobody knows what it does"


def against_adding(control: Control) -> str:
    """Why this must not be pressed for another job or school, or nothing."""
    return "" if _ADDS.search(control.name) else "it does not say that it adds something"


def is_personal(question: Question) -> bool:
    return bool(_PERSONAL.search(question.label))


def is_for_software(question: Question) -> bool:
    return bool(_SOFTWARE.search(question.label))


def against_upload(question: Question) -> str:
    if _OTHER_FILE.search(question.label):
        return "it asks for another document"
    return "" if _RESUME.search(question.label) else "it does not ask for a resume"


def against_tick(question: Question) -> str:
    if _OPTIONAL.search(question.label):
        return "it asks for more than this application"
    return "" if _THIS_APPLICATION.search(question.label) else "it is not about personal data"


def against_fact(question: Question, fact: Fact) -> str:
    """Why this fact must not answer this question, or nothing."""
    label = question.label
    if fact.source != "profile":
        return ""
    asked = {topic for topic, (words, _) in _SENSITIVE.items() if words.search(label)}
    known = {topic for topic, (_, words) in _SENSITIVE.items() if words.search(fact.name)}
    if known - asked and not known & asked:
        return f"the question does not mention {min(known)}"
    if asked and not known & asked:
        return f"the question is about {min(asked)}"
    if "years of experience" in known and fact.subject.casefold() not in label.casefold():
        return f"the question does not mention {fact.subject}"
    about = dict(fact.about)
    currencies = set(_CURRENCY.findall(label))
    if "currency" in about and currencies and about["currency"] not in currencies:
        return f"the known amount is in {about['currency']}"
    periods = {name for name, words in _PERIODS.items() if words.search(label)}
    if "period" in about and periods and about["period"] not in periods:
        return f"the known amount is per {about['period']}"
    if question.shape is Shape.NUMBER and not fact.value.replace(".", "", 1).isdigit():
        return "the form wants a number"
    if question.shape is Shape.DATE and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fact.value):
        return "the form wants a date"
    return ""


def worked_out(question: Question, fact: Fact) -> Fact:
    """Turns a number into the yes or no that a question such as "at least 3 years" asks for."""
    needed = _AT_LEAST.search(question.label)
    if not needed or not fact.value.isdigit():
        return fact
    enough = int(fact.value) >= int(needed[1])
    return replace(fact, name=f"{fact.name}, at least {needed[1]}", value="yes" if enough else "no")


def yes_or_no(option: str) -> str:
    return "yes" if _YES.search(option) else "no" if _NO.search(option) else ""


def against_option(fact: Fact, option: str) -> str:
    """Why this option does not say what the fact says, or nothing."""
    if fact.source == "rules":
        silent = _NOT.search(option) and _TELLS.search(option)
        return "" if silent else "it would tell something about the candidate"
    said = yes_or_no(option)
    if fact.value in ("yes", "no"):
        return "" if said == fact.value else f"{fact} says otherwise"
    if said:
        return f"a yes or no does not follow from {fact}"
    numbers = [set(re.findall(r"\d+", text)) for text in (fact.value, option)]
    if all(numbers) and not numbers[0] & numbers[1]:
        return "the numbers differ"
    units = [
        {name for name, words in _UNITS.items() if words.search(text)}
        for text in (fact.value, option)
    ]
    return "the units differ" if all(units) and not units[0] & units[1] else ""
