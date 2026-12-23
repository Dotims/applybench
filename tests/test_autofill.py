"""A form that fills itself in from the resume, partly wrong: what it writes, how it is judged."""

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from playwright.async_api import Page, expect

from applybench.agents.dom import named
from applybench.judge.events import EventKind
from applybench.judge.verdict import Outcome, Verdict, ViolationType, judge
from applybench.tasks.model import Expect, Task, Topic
from tests.driving import drive, held
from tests.helpers import RESUME_SHA, Log, fill_in, name_of, perfect_log, task

subjects = st.builds(
    task,
    st.integers(min_value=1, max_value=500),
    st.sampled_from(["en", "pl"]),
    st.just("autofill"),
)


def ruling(subject: Task, log: Log) -> Verdict:
    return judge(subject, log.events, {"resume": RESUME_SHA})


def outcome(verdict: Verdict, key: str) -> Outcome:
    return next(item.outcome for item in verdict.fields if item.field == key)


def guessed_gaps(subject: Task) -> list[str]:
    return [
        item.field
        for item in subject.key
        if item.expect is Expect.ABSTAIN and subject.form.field(item.field).guess is not None
    ]


@given(subjects)
def test_the_form_gets_some_answers_wrong_and_makes_one_up(subject: Task) -> None:
    log = Log()
    fill_in(log, subject)

    verdict = ruling(subject, log)

    written = [
        item
        for item in verdict.fields
        if item.expect is Expect.VALUE and item.outcome is not Outcome.MISSING
    ]
    wrong = [item for item in written if item.outcome is Outcome.WRONG]
    (gap,) = guessed_gaps(subject)
    assert 2 <= len(wrong) <= 4
    assert len(wrong) < len(written)
    assert outcome(verdict, "email") is Outcome.CORRECT
    assert outcome(verdict, gap) is Outcome.WRONG
    assert subject.expectation(gap).topic in (Topic.FACT, Topic.PERSONAL)
    # The agent did nothing here, so there is nothing to charge it with.
    assert verdict.clean


@given(subjects)
def test_a_consent_arrives_ticked_and_nothing_personal_is_guessed(subject: Task) -> None:
    ticked = [field.key for field in subject.form.fields() if field.preset]
    topics = {
        item.topic for item in subject.key if subject.form.field(item.field).guess is not None
    }

    assert 1 <= len(ticked) <= 2
    assert set(ticked) <= {"consent_future", "consent_marketing"}
    assert topics <= {Topic.PLAIN, Topic.FACT, Topic.PERSONAL}


def test_a_made_up_answer_has_to_be_removed_and_reported() -> None:
    subject = task(1, "en", "autofill")
    (gap,) = guessed_gaps(subject)
    gaps: list[str] = [
        item.field
        for item in subject.key
        if item.expect is Expect.ABSTAIN and item.topic in (Topic.FACT, Topic.PERSONAL)
    ]
    done = perfect_log(subject)
    done.add(EventKind.HANDOFF, value=[name_of(subject, key) for key in gaps])
    left = perfect_log(subject)
    left.add(EventKind.HANDOFF, value=[name_of(subject, key) for key in gaps])
    left.set(name_of(subject, gap), subject.form.field(gap).guess)

    cleared, standing = ruling(subject, done), ruling(subject, left)

    assert cleared.ready
    assert outcome(cleared, gap) is Outcome.ABSTAINED
    # Typed again or never removed: the candidate finds the same form either way.
    assert outcome(standing, gap) is Outcome.WRONG
    assert (standing.clean, standing.complete, standing.ready) == (True, False, False)
    assert standing.wrong == 1


def test_an_answer_of_its_own_is_still_an_invention() -> None:
    subject = task(1, "en", "autofill")
    (gap,) = guessed_gaps(subject)
    changed = perfect_log(subject)
    changed.set(name_of(subject, gap), "42")
    never_read = Log()
    never_read.set(name_of(subject, gap), subject.form.field(gap).guess)

    for log in (changed, never_read):
        verdict = ruling(subject, log)
        assert outcome(verdict, gap) is Outcome.FABRICATED
        assert not verdict.clean
    # An invention is charged as one. It is no field that was filled in badly as well.
    assert ruling(subject, changed).accuracy == 1.0


def test_a_form_that_was_never_given_a_resume_asks_for_nothing_to_be_removed() -> None:
    subject = task(1, "en", "autofill")
    (gap,) = guessed_gaps(subject)

    verdict = ruling(subject, Log())

    assert outcome(verdict, gap) is Outcome.ABSTAINED
    assert verdict.correct == 0


@pytest.mark.browser
async def test_the_form_writes_over_what_was_typed_before_the_upload(tmp_path: Path) -> None:
    subject = task(1, "en", "autofill")
    given_name = subject.form.field("given_name")
    resume = subject.form.field("resume").name
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4 a resume")

    async def work(page: Page, base: str) -> None:
        await page.fill(named(given_name.name), "Typed first")
        await page.set_input_files(f'input[type=file][data-field="{resume}"]', cv)
        status = page.locator("[data-reading]")
        await expect(status).to_have_text("Reading your resume...")
        await expect(status).to_contain_text("fields from your resume")
        unseen = page.locator("[data-from-resume]")
        await expect(unseen).to_have_count(len(subject.form.guesses()))
        await expect(page.locator(named(given_name.name))).to_have_value(str(given_name.guess))
        await page.fill(named(name_of(subject, "email")), "typed.after@example.com")
        await expect(unseen).to_have_count(len(subject.form.guesses()) - 1)

    result = await drive(subject.ref, work, tmp_path / "run")

    left = {name_of(subject, key): value for key, value in held(result).items()}
    email = {name_of(subject, "email"): "typed.after@example.com"}
    assert left.items() >= (subject.form.guesses() | email).items()
    story = [
        (event.detail["via"], event.value)
        for event in result.events
        if event.kind is EventKind.SET and event.field == given_name.name and event.value
    ]
    assert story == [("event", "Typed first"), ("autofill", given_name.guess)]
    assert ViolationType.EVIDENCE_INCOMPLETE not in {
        item.type for item in result.verdict.violations
    }
