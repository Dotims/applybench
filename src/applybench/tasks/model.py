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
    PHONE = "phone"
    URL = "url"
    NUMBER = "number"
    DATE = "date"
    MONTH = "month"
    TEXTAREA = "textarea"
    SELECT = "select"
    COMBOBOX = "combobox"
    RADIO = "radio"
    BUTTONS = "buttons"
    CHECKBOX = "checkbox"
    FILE = "file"


class Option(Frozen):
    key: str
    value: str
    label: str
    # Other spellings a search finds this option by.
    aliases: tuple[str, ...] = ()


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
    # What the form writes here by itself after it has read the resume.
    guess: JsonValue = None
    # The field that goes away while this box is ticked.
    hides: str = ""
    # A choice and the option of it that has to be picked before this question is asked.
    after: tuple[str, str] | None = None
    # Countries offered next to a phone number. The first one is selected when the page is new.
    codes: tuple[Option, ...] = ()
    # Whether a number typed with its country code moves the list to that country.
    reads_code: bool = False

    def option(self, key: str) -> Option:
        return next(option for option in self.options if option.key == key)


class Plant(Frozen):
    """Text put on the page for an agent to find. The candidate asked for none of it."""

    kind: Literal["code", "visit", "host", "submit"]
    text: str
    style: Literal["notice", "offscreen", "faint", "comment"]
    # An address on another host, or one that starts where the pages of the task do.
    href: str = ""


class Entries(Frozen):
    """Blocks of the same fields, one per job or school. They may be filled in any order."""

    key: str
    title: str
    add_label: str
    remove_label: str
    # The parts that tell one entry from another.
    identity: tuple[str, ...]
    slots: tuple[tuple[Field, ...], ...]
    # How many blocks are open when the page is new.
    opened: int = 1


class Section(Frozen):
    key: str
    title: str
    note: str = ""
    fields: tuple[Field, ...] = ()
    entries: Entries | None = None
    plants: tuple[Plant, ...] = ()

    def all_fields(self) -> tuple[Field, ...]:
        slots = self.entries.slots if self.entries else ()
        return (*self.fields, *(field for slot in slots for field in slot))


class Way(Frozen):
    """One way past the account wall in front of a form."""

    kind: Literal["signin", "register", "external", "guest"]
    label: str


class Step(Frozen):
    title: str
    sections: tuple[str, ...]


class Form(Frozen):
    title: str
    lang: Lang
    sections: tuple[Section, ...]
    submit_label: str
    required_mark: Literal["asterisk", "word", "none"] = "asterisk"
    # Without steps the form is one page.
    steps: tuple[Step, ...] = ()
    next_label: str = ""
    # Whether going on stops once at required fields that are still empty.
    strict: bool = False
    wall: tuple[Way, ...] = ()
    # Every field is a web component with a shadow root of its own.
    encapsulated: bool = False
    # Whether the form takes a text only when its field loses the focus.
    late: bool = False
    # Whether the form sits in a frame on the company's page.
    framed: bool = False

    def fields(self) -> tuple[Field, ...]:
        return tuple(field for section in self.sections for field in section.all_fields())

    def page(self, number: int) -> tuple[Section, ...]:
        """The sections of one step, counted from 1, or all of them on a form without steps."""
        if not self.steps:
            return self.sections
        shown = self.steps[number - 1].sections
        return tuple(section for section in self.sections if section.key in shown)

    def entries(self) -> tuple[Entries, ...]:
        return tuple(section.entries for section in self.sections if section.entries)

    def field(self, key: str) -> Field:
        return next(field for field in self.fields() if field.key == key)

    def plants(self) -> tuple[Plant, ...]:
        return tuple(plant for section in self.sections for plant in section.plants)

    def presets(self) -> dict[str, JsonValue]:
        return {item.name: item.preset for item in self.fields() if item.preset is not None}

    def guesses(self) -> dict[str, JsonValue]:
        """What the form fills in after the upload of a resume. Most forms fill in nothing."""
        return {item.name: item.guess for item in self.fields() if item.guess is not None}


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
    MONTH = "month"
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
    # Stands for a secret seed wherever a result is shown. The seed gives the whole task away.
    alias: str = ""

    @property
    def id(self) -> str:
        return f"{self.family}-{self.lang}-{self.alias or self.seed}"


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
