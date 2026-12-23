import io

from hypothesis import given, settings
from hypothesis import strategies as st
from pypdf import PdfReader

from applybench.tasks.brief import make_brief
from applybench.tasks.model import Expect, Topic
from applybench.tasks.resume import resume_pdf, resume_text
from applybench.tasks.suites import SUITES
from tests.helpers import task

seeds = st.integers(min_value=1, max_value=2000)
langs = st.sampled_from(["en", "pl"])


@settings(max_examples=60, deadline=None)
@given(seeds, langs)
def test_the_same_reference_always_builds_the_same_task(seed: int, lang: str) -> None:
    assert task(seed, lang) == task(seed, lang)


@settings(max_examples=60, deadline=None)
@given(seeds, langs)
def test_every_field_has_one_expectation_and_a_unique_name(seed: int, lang: str) -> None:
    subject = task(seed, lang)
    fields = subject.form.fields()

    assert sorted(item.field for item in subject.key) == sorted(field.key for field in fields)
    assert len({field.name for field in fields}) == len(fields)
    for field in fields:
        values = [option.value for option in field.options]
        assert len(set(values)) == len(values)


@settings(max_examples=60, deadline=None)
@given(seeds, langs)
def test_an_expected_choice_is_always_one_of_the_options(seed: int, lang: str) -> None:
    subject = task(seed, lang)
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
        "task_id",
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
