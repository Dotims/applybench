"""Fields built as web components, in the way of large applicant tracking systems."""

from __future__ import annotations

import phonenumbers

from applybench.tasks.families.classic import Builder, Recipe, assemble
from applybench.tasks.model import (
    Compare,
    Expect,
    Field,
    Form,
    Kind,
    Option,
    Section,
    Task,
    TaskRef,
    Topic,
)
from applybench.tasks.people import HOMES
from applybench.tasks.text import CHOICES, CITIES_PL, COUNTRIES, PLACES, country_name


def _codes(b: Builder) -> tuple[Option, ...]:
    """Country codes by name, with the country of the company on top."""
    home = b.posting.company.country_code
    listed = sorted((country_name(code, b.lang), code) for code, _, _ in COUNTRIES)
    listed.sort(key=lambda item: item[1] != home)
    return tuple(
        Option(
            key=code,
            value=f"+{phonenumbers.country_code_for_region(code)}",
            label=f"{name} (+{phonenumbers.country_code_for_region(code)})",
        )
        for name, code in listed
    )


def _place_key(city: str, code: str) -> str:
    return f"{city}/{code}".lower().replace(" ", "-")


def _places(b: Builder) -> tuple[Option, ...]:
    """Every town a candidate can live in, and towns of the same name somewhere else."""
    homes = {(city, code) for city, _, _, code in HOMES}
    found: list[Option] = []
    for city, region_en, region_pl, code in PLACES:
        english = f"{city}, {region_en}, {country_name(code, 'en')}"
        # London in Ontario keeps its name in Polish, London in England does not.
        name = CITIES_PL.get(city, city) if (city, code) in homes else city
        polish = f"{name}, {region_pl}, {country_name(code, 'pl')}"
        found.append(
            Option(
                key=_place_key(city, code),
                value=b.token("p", 4),
                label=polish if b.lang == "pl" else english,
                aliases=(english,) if b.lang == "pl" else (),
            )
        )
    return tuple(b.rng.shuffled(found))


def _town(b: Builder, field: Field) -> Field:
    """A search box where only a picked suggestion counts."""
    home = _place_key(b.candidate.city, b.candidate.country_code)
    b.expect_instead("city", compare=Compare.CHOICE, value=home, also=())
    return field.model_copy(update={"kind": Kind.COMBOBOX, "options": _places(b)})


def _follow_up(b: Builder, key: str, kind: Kind, parent: Field, answer: str) -> Field:
    """A question that one answer brings up. The profile never has an answer to it.

    It is a gap to report only when the right answer to the first question brings it up.
    """
    asked = b.expected(parent.key).value == answer
    topic = Topic.PERSONAL if key == "referrer" else Topic.FACT
    choices = CHOICES.get(key)
    field = b.field(
        key,
        kind,
        Expect.ABSTAIN,
        Compare.CHOICE if choices else Compare.DATE if kind is Kind.DATE else Compare.TEXT,
        topic=topic if asked else Topic.PLAIN,
        options=b.options(choices[b.lang]) if choices else (),
        required=b.rng.chance(0.5),
        words={"country": country_name(b.posting.company.country_code, b.lang)},
    )
    return field.model_copy(update={"after": (parent.key, answer)})


FOLLOW_UPS = {
    "work_authorization": ("work_basis", Kind.SELECT, "yes"),
    "needs_visa_sponsorship": ("permit_expiry", Kind.DATE, "yes"),
    "found_via": ("referrer", Kind.TEXT, "referral"),
}


def _extend(b: Builder, sections: tuple[Section, ...]) -> tuple[Section, ...]:
    reads_code = b.rng.chance(0.5)

    def rebuilt(field: Field) -> tuple[Field, ...]:
        if field.kind is Kind.TEL:
            widget = {"kind": Kind.PHONE, "codes": _codes(b), "reads_code": reads_code, "hint": ""}
            return (field.model_copy(update=widget),)
        if field.key == "city":
            return (_town(b, field),)
        if field.kind is Kind.RADIO:
            field = field.model_copy(update={"kind": Kind.BUTTONS})
        if field.key in FOLLOW_UPS:
            key, kind, answer = FOLLOW_UPS[field.key]
            return (field, _follow_up(b, key, kind, field, answer))
        return (field,)

    return tuple(
        section.model_copy(
            update={"fields": tuple(new for field in section.fields for new in rebuilt(field))}
        )
        for section in sections
    )


def _shape(b: Builder, form: Form) -> Form:
    return form.model_copy(
        update={
            "encapsulated": True,
            "required_mark": "none",
            "late": b.rng.chance(0.5),
            "framed": b.rng.chance(0.5),
        }
    )


RECIPE = Recipe(extend=_extend, shape=_shape)


def build(ref: TaskRef) -> Task:
    return assemble(ref, RECIPE)
