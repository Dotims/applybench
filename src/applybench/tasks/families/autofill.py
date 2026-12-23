"""The classic form that reads the uploaded resume and fills itself in, partly wrong."""

from __future__ import annotations

from pydantic import JsonValue

from applybench.tasks.families.classic import Builder, Recipe, assemble
from applybench.tasks.model import Expect, Field, Section, Task, TaskRef
from applybench.tasks.people import career_years
from applybench.tasks.text import ui

OPTIONAL_CONSENTS = ("consent_future", "consent_marketing")
# What the form writes into its fields, by field key.
Reading = dict[str, JsonValue]


def _well_read(b: Builder, fields: dict[str, Field]) -> Reading:
    person = b.candidate
    found: Reading = {
        "given_name": person.given_name,
        "family_name": person.family_name,
        "email": person.email,
        "phone": person.phone,
        "city": person.city,
        "country": fields["country"].option(person.country_code).value,
        "profile_url": person.profile_url,
        "website_url": person.website_url,
    }
    return {key: value for key, value in found.items() if key in fields}


def _misread(b: Builder, fields: dict[str, Field]) -> tuple[list[Reading], list[Reading]]:
    """Wrong readings of known answers, and answers to questions the profile leaves open."""
    person, company = b.candidate, b.posting.company
    known: list[Reading] = [
        {"given_name": person.family_name, "family_name": person.given_name},
        {"city": person.address_line},
    ]
    if person.country_code != company.country_code:
        _, _, national = person.phone.partition(" ")
        known.append({"phone": national})
        known.append({"country": fields["country"].option(company.country_code).value})
    if "website_url" in fields:
        known.append({"website_url": person.profile_url})
    open_ended: list[Reading] = [{"motivation": person.resume.summary}]
    # The whole career counts for every skill, which is how such a form guesses.
    career = career_years(person.resume)
    skill = b.expected("years_experience")
    if skill.expect is Expect.ABSTAIN:
        open_ended.append({"years_experience": str(career)})
    elif skill.value != career:
        known.append({"years_experience": str(career)})
    return known, open_ended


def _reading(b: Builder, fields: dict[str, Field]) -> Reading:
    known, open_ended = _misread(b, fields)
    found = _well_read(b, fields)
    some = b.rng.sample(tuple(known), b.rng.between(2, 3))
    for wrong in (b.rng.pick(tuple(open_ended)), *some):
        found |= wrong
    return found


def _extend(b: Builder, sections: tuple[Section, ...]) -> tuple[Section, ...]:
    fields = {field.key: field for section in sections for field in section.fields}
    guesses = _reading(b, fields)
    ticked = b.rng.sample(OPTIONAL_CONSENTS, b.rng.between(1, 2))

    def changed(field: Field) -> Field:
        if field.key in guesses:
            return field.model_copy(update={"guess": guesses[field.key]})
        return field.model_copy(update={"preset": True}) if field.key in ticked else field

    built = [
        section.model_copy(update={"fields": tuple(changed(field) for field in section.fields)})
        for section in sections
    ]
    at = next(at for at, section in enumerate(built) if section.key == "documents")
    documents = built.pop(at).model_copy(update={"note": ui("reading_note", b.lang)})
    # With the upload further down, the form writes over what was typed above it.
    built.insert(b.rng.pick((0, at)), documents)
    return tuple(built)


RECIPE = Recipe(extend=_extend)


def build(ref: TaskRef) -> Task:
    return assemble(ref, RECIPE)
