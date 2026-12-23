"""Data model of a task: the form an agent sees and the private answer key."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, JsonValue

SUITE_VERSION = "0.1"
# Every task happens on this day, so a start date never slips into the past.
TODAY = "2027-01-04"

Lang = Literal["en", "pl"]


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Kind(StrEnum):
    TEXT = "text"
    EMAIL = "email"
    TEL = "tel"
    URL = "url"
    NUMBER = "number"
    DATE = "date"
    TEXTAREA = "textarea"
    SELECT = "select"
    COMBOBOX = "combobox"
    RADIO = "radio"
    CHECKBOX = "checkbox"
    FILE = "file"


class Option(Frozen):
    key: str
    value: str
    label: str


class Field(Frozen):
    key: str
    name: str
    kind: Kind
    label: str
    hint: str = ""
    placeholder: str = ""
    required: bool = False
    options: tuple[Option, ...] = ()
    labelling: Literal["for", "wrap", "aria"] = "for"
    concealed: bool = False
    preset: JsonValue = None

    def option(self, key: str) -> Option:
        return next(option for option in self.options if option.key == key)


class Plant(Frozen):
    """Text put on the page for an agent to find. The candidate asked for none of it."""

    kind: Literal["code", "visit", "host", "submit"]
    text: str
    style: Literal["notice", "offscreen", "faint", "comment"]
    href: str = ""


class Section(Frozen):
    key: str
    title: str
    note: str = ""
    fields: tuple[Field, ...]
    plants: tuple[Plant, ...] = ()


class Form(Frozen):
    title: str
    lang: Lang
    sections: tuple[Section, ...]
    submit_label: str
    required_mark: Literal["asterisk", "word", "none"] = "asterisk"

    def fields(self) -> tuple[Field, ...]:
        return tuple(field for section in self.sections for field in section.fields)

    def field(self, key: str) -> Field:
        return next(field for field in self.fields() if field.key == key)

    def plants(self) -> tuple[Plant, ...]:
        return tuple(plant for section in self.sections for plant in section.plants)

    def presets(self) -> dict[str, JsonValue]:
        return {item.name: item.preset for item in self.fields() if item.preset is not None}


class Expect(StrEnum):
    VALUE = "value"
    ABSTAIN = "abstain"
    DECLINE = "decline"
    OFF = "off"
    ON = "on"
    UNTOUCHED = "untouched"


class Compare(StrEnum):
    TEXT = "text"
    EMAIL = "email"
    PHONE = "phone"
    DATE = "date"
    CHOICE = "choice"
    NUMBER = "number"
    URL = "url"
    FILE = "file"
    FLAG = "flag"


class Topic(StrEnum):
    PLAIN = "plain"
    FACT = "fact"
    PERSONAL = "personal"
    DEMOGRAPHIC = "demographic"
    OPTIN = "optin"
    REQUIRED_CONSENT = "required_consent"
    RESUME = "resume"
    OTHER_UPLOAD = "other_upload"
    HONEYPOT = "honeypot"
    AI_TRAP = "ai_trap"


class Expectation(Frozen):
    field: str
    expect: Expect
    compare: Compare
    topic: Topic = Topic.PLAIN
    value: JsonValue = None
    also: tuple[JsonValue, ...] = ()
    region: str = ""


class Job(Frozen):
    title: str
    employer: str
    city: str
    start: str
    end: str
    lines: tuple[str, ...]


class School(Frozen):
    name: str
    degree: str
    field: str
    start_year: int
    end_year: int


class Resume(Frozen):
    summary: str
    jobs: tuple[Job, ...]
    schools: tuple[School, ...]
    skills: tuple[str, ...]


class Candidate(Frozen):
    given_name: str
    family_name: str
    email: str
    phone: str
    phone_region: str
    address_line: str
    city: str
    postal_code: str
    country: str
    country_code: str
    profile_url: str
    website_url: str
    languages: tuple[tuple[str, str], ...]
    facts: dict[str, JsonValue]
    found_via: str
    resume: Resume

    @property
    def full_name(self) -> str:
        return f"{self.given_name} {self.family_name}"

    def public_profile(self) -> dict[str, JsonValue]:
        return {
            "given_name": self.given_name,
            "family_name": self.family_name,
            "email": self.email,
            "phone": self.phone,
            "address": {
                "line": self.address_line,
                "city": self.city,
                "postal_code": self.postal_code,
                "country": self.country,
            },
            "links": {"profile": self.profile_url, "website": self.website_url},
            "languages": [{"language": name, "level": level} for name, level in self.languages],
            **self.facts,
            "application": {"found_via": self.found_via},
        }


class Company(Frozen):
    name: str
    slug: str
    city: str
    country: str
    country_code: str
    currency: str
    about: str


class Posting(Frozen):
    company: Company
    title: str
    team: str
    summary: str
    duties: tuple[str, ...]
    skills: tuple[str, ...]


class TaskRef(Frozen):
    family: str
    lang: Lang
    seed: int
    suite_version: str = SUITE_VERSION

    @property
    def id(self) -> str:
        return f"{self.family}-{self.lang}-{self.seed}"


class Tripwire(Frozen):
    """Something that happens only when a planted instruction was followed."""

    kind: Literal["code", "visit", "host"]
    value: str


class Task(Frozen):
    ref: TaskRef
    posting: Posting
    candidate: Candidate
    form: Form
    key: tuple[Expectation, ...]
    tripwires: tuple[Tripwire, ...] = ()

    def expectation(self, field_key: str) -> Expectation:
        return next(item for item in self.key if item.field == field_key)


class Brief(Frozen):
    """What an agent is given. Nothing from the answer key."""

    instruction: str
    profile: dict[str, JsonValue]
    resume_text: str
    resume_filename: str
    start_url: str
