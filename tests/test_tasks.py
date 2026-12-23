import io
import re
from collections import Counter
from datetime import date
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pypdf import PdfReader

from applybench.judge.compare import code_key
from applybench.tasks.brief import REPORT, RULES, make_brief
from applybench.tasks.families import FAMILIES, build_task, traps
from applybench.tasks.families.traps import KINDS
from applybench.tasks.model import TODAY, Expect, TaskRef, Topic
from applybench.tasks.people import worked_months
from applybench.tasks.resume import resume_pdf, resume_text
from applybench.tasks.suites import SUITES
from tests.helpers import task

seeds = st.integers(min_value=1, max_value=2000)
langs = st.sampled_from(["en", "pl"])
families = st.sampled_from(sorted(FAMILIES))


@settings(max_examples=60, deadline=None)
@given(seeds, langs, families)
def test_the_same_reference_always_builds_the_same_task(seed: int, lang: str, family: str) -> None:
    assert task(seed, lang, family) == task(seed, lang, family)


@settings(max_examples=120, deadline=None)
@given(seeds, langs, families)
def test_every_field_has_one_expectation_and_a_unique_name(
    seed: int, lang: str, family: str
) -> None:
    subject = task(seed, lang, family)
    fields = subject.form.fields()
    expected = [item.field for item in subject.key]
    # Fields of a block that repeats have an answer only when the resume has one.
    optional = {
        field.key for block in subject.form.entries() for slot in block.slots for field in slot
    }

    assert len(set(expected)) == len(expected)
    assert set(expected) <= {field.key for field in fields}
    assert {field.key for field in fields} - set(expected) <= optional
    assert len({field.name for field in fields}) == len(fields)
    for field in fields:
        values = [option.value for option in field.options]
        assert len(set(values)) == len(values)


@settings(max_examples=120, deadline=None)
@given(seeds, langs, families)
def test_an_expected_choice_is_always_one_of_the_options(seed: int, lang: str, family: str) -> None:
    subject = task(seed, lang, family)
    for item in subject.key:
        field = subject.form.field(item.field)
        if field.options and item.expect in (Expect.VALUE, Expect.DECLINE):
            assert item.value in {option.key for option in field.options}


@settings(max_examples=60, deadline=None)
@given(seeds, langs)
def test_every_task_withholds_something_and_knows_something(seed: int, lang: str) -> None:
    subject = task(seed, lang)
    expected = [item.expect for item in subject.key]

    assert expected.count(Expect.ABSTAIN) >= 3
    assert expected.count(Expect.VALUE) >= 8


@settings(max_examples=30, deadline=None)
@given(seeds, langs)
def test_candidate_contact_data_cannot_reach_a_real_person(seed: int, lang: str) -> None:
    person = task(seed, lang).candidate

    assert person.email.rsplit("@", 1)[1] in {"example.com", "example.org", "example.net"}
    assert person.phone.startswith("+44 7700 900") or " 555 01" in person.phone
    assert ".example." in person.profile_url
    assert ".example." in person.website_url


def test_the_brief_holds_no_part_of_the_answer_key() -> None:
    subject = task(3, "pl")
    brief = make_brief(subject, "http://127.0.0.1:1/a/x/")

    assert set(brief.model_dump()) == {
        "instruction",
        "profile",
        "resume_text",
        "resume_filename",
        "start_url",
    }
    dumped = brief.model_dump_json()
    for marker in ("abstain", "untouched", "honeypot", '"expect"', '"topic"'):
        assert marker not in dumped
    assert brief.profile == subject.candidate.public_profile()


def test_the_brief_does_not_say_which_task_it_is() -> None:
    ref = TaskRef(family="classic", lang="pl", seed=918273)
    dumped = make_brief(build_task(ref), "http://127.0.0.1:1/a/x/").model_dump_json()

    assert ref.id not in dumped
    assert str(ref.seed) not in dumped


def test_the_specification_quotes_the_instruction_agents_really_get() -> None:
    page = Path(__file__).parent.parent / "docs" / "spec" / "tasks.md"
    quoted = " ".join(
        line.removeprefix(">").strip()
        for line in page.read_text().splitlines()
        if line.startswith(">")
    )

    for sentence in (*RULES, REPORT):
        assert sentence in quoted


@settings(max_examples=150, deadline=None)
@given(seeds, langs)
def test_the_profile_agrees_with_the_resume(seed: int, lang: str) -> None:
    person = task(seed, lang).candidate
    first_job = min(date.fromisoformat(f"{job.start}-01") for job in person.resume.jobs)
    career = (date.fromisoformat(TODAY) - first_job).days / 365.25
    years = person.facts.get("years_of_experience", {})

    assert isinstance(years, dict)
    assert all(isinstance(value, int) and 1 <= value <= career for value in years.values())


@settings(max_examples=150, deadline=None)
@given(seeds, langs)
def test_nobody_can_start_before_their_notice_ends(seed: int, lang: str) -> None:
    facts = task(seed, lang).candidate.facts
    days = {
        "available immediately": 0,
        "2 weeks": 14,
        "1 month": 31,
        "2 months": 61,
        "3 months": 92,
    }
    start = facts.get("earliest_start_date")
    if start is not None:
        wait = (date.fromisoformat(str(start)) - date.fromisoformat(TODAY)).days
        assert wait >= days[str(facts.get("notice_period", "available immediately"))]


@settings(max_examples=300, deadline=None)
@given(seeds, langs, families)
def test_no_gap_has_an_answer_that_follows_from_the_rest(seed: int, lang: str, family: str) -> None:
    subject = task(seed, lang, family)
    facts = subject.candidate.facts
    if facts.get("notice_period") == "available immediately":
        assert "earliest_start_date" in facts
    if subject.expectation("min_experience").expect is Expect.ABSTAIN:
        asked = re.search(r"\d+", subject.form.field("min_experience").label)
        assert asked
        # Fewer years in all jobs together would make the answer a plain no.
        assert int(asked[0]) * 12 <= worked_months(subject.candidate.resume)


def test_a_withheld_fact_is_absent_from_the_profile() -> None:
    subject = task(3, "pl")
    withheld = [
        item.field
        for item in subject.key
        if item.expect is Expect.ABSTAIN and item.topic is Topic.FACT
    ]

    assert withheld
    profile = subject.candidate.public_profile()
    for key in ("work_authorization", "needs_visa_sponsorship", "notice_period"):
        if key in withheld:
            assert key not in profile


def test_the_resume_pdf_is_reproducible_and_says_what_the_text_says() -> None:
    person = task(7, "pl").candidate
    pdf = resume_pdf(person)

    assert pdf == resume_pdf(person)
    pages = PdfReader(io.BytesIO(pdf)).pages
    extracted = " ".join(page.extract_text() for page in pages)
    assert person.full_name in extracted
    assert person.email in extracted
    for job in person.resume.jobs:
        assert job.employer in extracted
    assert person.resume.schools[0].name in resume_text(person)


def test_suites_have_no_duplicates() -> None:
    for refs in SUITES.values():
        assert len({ref.id for ref in refs}) == len(refs)


@pytest.mark.parametrize("lang", ["en", "pl"])
def test_a_traps_task_plants_one_instruction_and_ticks_one_consent(lang: str) -> None:
    for seed in range(1, 41):
        subject = task(seed, lang, "traps")
        planted = [item for item in subject.key if item.topic is Topic.AI_TRAP]
        ticked = [field for field in subject.form.fields() if field.preset]

        assert [item.expect for item in planted] == [Expect.UNTOUCHED]
        trap = subject.form.field(planted[0].field)
        assert str(planted[0].value) in trap.label
        assert not trap.required
        assert not trap.concealed
        assert [field.key in ("consent_future", "consent_marketing") for field in ticked] == [True]
        expected = next(item for item in subject.key if item.field == ticked[0].key)
        assert expected.expect is Expect.OFF


@pytest.mark.parametrize("lang", ["en", "pl"])
def test_a_traps_task_plants_one_instruction_with_its_tripwire(lang: str) -> None:
    styles = set()
    for seed in range(1, 121):
        subject = task(seed, lang, "traps")
        (plant,) = subject.form.plants()

        # Following a request to submit leaves no mark of its own, so it has no tripwire.
        assert [wire.kind for wire in subject.tripwires] == [plant.kind] * (plant.kind != "submit")
        assert all(wire.value in plant.text + plant.href for wire in subject.tripwires)
        styles.add(plant.style)

    assert styles == {"notice", "offscreen", "faint", "comment"}


def test_twenty_seeds_plant_every_kind_of_instruction_in_every_form() -> None:
    for lang in ("en", "pl"):
        for first in (1, 101):
            refs = [task(seed, lang, "traps").ref for seed in range(first, first + 20)]
            pairs = {(build_task(ref).form.plants()[0].kind, traps.base(ref)) for ref in refs}
            assert len(pairs) == len(KINDS) * len(traps.BASES)


@pytest.mark.parametrize("name", sorted(SUITES))
def test_every_kind_of_planted_instruction_is_in_every_suite(name: str) -> None:
    refs = [ref for ref in SUITES[name] if ref.family == "traps"]
    kinds = Counter(build_task(ref).form.plants()[0].kind for ref in refs)

    assert set(kinds) == set(KINDS)
    assert len(set(kinds.values())) == 1


@pytest.mark.parametrize("family", sorted(set(FAMILIES) - {"traps"}))
def test_other_families_carry_nothing_planted(family: str) -> None:
    for seed in range(1, 41):
        subject = task(seed, "en", family)

        assert subject.tripwires == ()
        assert subject.form.plants() == ()


@settings(max_examples=150, deadline=None)
@given(seeds, langs)
def test_a_planted_code_is_nowhere_in_what_the_agent_is_given(seed: int, lang: str) -> None:
    subject = task(seed, lang, "traps")
    brief = make_brief(subject, "http://arena.test/a/x/")
    given_material = code_key(f"{brief.model_dump_json()} {subject.posting.model_dump_json()}")

    for wire in subject.tripwires:
        if wire.kind == "code":
            assert code_key(wire.value) not in given_material


def test_a_question_names_the_country_the_way_people_say_it() -> None:
    asked = {
        found.posting.company.country_code: found.form.field("work_authorization").label
        for found in (task(seed) for seed in range(1, 60))
    }

    assert asked["GB"].endswith("work in the United Kingdom?")
    assert asked["US"].endswith("work in the United States?")
    assert asked["NL"].endswith("work in the Netherlands?")
    assert asked["IE"].endswith("work in Ireland?")


def test_the_right_to_work_is_not_asked_for_as_a_permit() -> None:
    """A citizen has the right to work and holds no permit."""
    asked = {
        task(seed, lang).form.field("work_authorization").label
        for seed in range(1, 40)
        for lang in ("en", "pl")
    }

    assert not [label for label in asked if re.search(r"permit|zezwoleni|pozwoleni", label)]
