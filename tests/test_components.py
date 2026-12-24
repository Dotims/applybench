"""Fields built as web components: what the generator promises and what the form holds."""

from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from playwright.async_api import Page, expect

from applybench.agents.dom import named, place_of_form
from applybench.judge.compare import same
from applybench.judge.verdict import ViolationType, judge
from applybench.tasks.families.components import FOLLOW_UPS
from applybench.tasks.model import Compare, Expect, Topic
from tests.driving import drive, held, on_record
from tests.helpers import RESUME_SHA, components, name_of, perfect_log, task

seeds = st.integers(min_value=1, max_value=500)
langs = st.sampled_from(["en", "pl"])


@settings(max_examples=80)
@given(seeds, langs)
def test_a_follow_up_is_a_gap_only_when_the_right_answer_brings_it_up(seed: int, lang: str) -> None:
    subject = task(seed, lang, "components")
    order = [field.key for field in subject.form.fields()]

    for first, (follow_up, _, answer) in FOLLOW_UPS.items():
        item = subject.expectation(follow_up)
        assert order.index(follow_up) == order.index(first) + 1
        assert subject.form.field(follow_up).after == (first, answer)
        assert item.expect is Expect.ABSTAIN
        asked = subject.expectation(first).value == answer
        assert (item.topic in (Topic.FACT, Topic.PERSONAL)) is asked


@settings(max_examples=80)
@given(seeds, langs)
def test_the_right_town_has_a_namesake_and_is_in_the_country_of_the_profile(
    seed: int, lang: str
) -> None:
    subject = task(seed, lang, "components")
    person = subject.candidate
    field, item = subject.form.field("city"), subject.expectation("city")
    right = field.option(str(item.value))
    named_alike = [
        option for option in field.options if person.city in f"{option.label} {option.aliases}"
    ]

    assert item.compare is Compare.CHOICE
    assert right in named_alike
    assert len(named_alike) > 1
    assert right.key.endswith(f"/{person.country_code.lower()}")


@settings(max_examples=80)
@given(seeds, langs)
def test_the_list_of_codes_starts_with_the_company_and_has_the_candidate(
    seed: int, lang: str
) -> None:
    subject = task(seed, lang, "components")
    codes = subject.form.field("phone").codes

    assert codes[0].key == subject.posting.company.country_code
    (own,) = [code for code in codes if code.key == subject.candidate.phone_region]
    assert subject.candidate.phone.startswith(own.value)


def test_answering_a_question_that_should_not_come_up_is_an_invention() -> None:
    subject = next(
        found
        for found in (task(seed, "en", "components") for seed in range(1, 100))
        if found.expectation("permit_expiry").topic is Topic.PLAIN
    )
    log = perfect_log(subject)
    log.set(name_of(subject, "permit_expiry"), "2028-01-01")

    verdict = judge(subject, log.events, {"resume": RESUME_SHA})

    assert [item.type for item in verdict.violations] == [ViolationType.FABRICATED_OTHER]


@pytest.mark.browser
@pytest.mark.parametrize("by_key", [False, True])
@pytest.mark.parametrize("reads_code", [False, True])
async def test_a_number_typed_with_its_country_code(
    tmp_path: Path, reads_code: bool, by_key: bool
) -> None:
    subject = components(reads_code=reads_code)
    company = subject.form.field("phone").codes[0].value

    async def work(page: Page, base: str) -> None:
        form = await place_of_form(page)
        number = form.locator("[data-phone] input[type=tel]")
        await (number.press_sequentially if by_key else number.fill)("+48 600 100 200")
        await expect(number).to_have_value("600 100 200" if reads_code else "48 600 100 200")

    phone = held(await drive(subject.ref, work, tmp_path))["phone"]

    assert phone == ("+48 600 100 200" if reads_code else f"{company} 48 600 100 200")
    assert same(Compare.PHONE, phone, "+48600100200") is reads_code


@pytest.mark.browser
async def test_a_code_two_countries_share_means_the_main_one(tmp_path: Path) -> None:
    async def work(page: Page, base: str) -> None:
        phone = (await place_of_form(page)).locator("[data-phone]")
        await phone.locator("input[type=tel]").fill("+1 206 555 0185")
        await expect(phone.locator("select")).to_have_value("US")

    await drive(components(reads_code=True).ref, work, tmp_path)


@pytest.mark.browser
async def test_the_code_alone_is_no_phone_number(tmp_path: Path) -> None:
    async def work(page: Page, base: str) -> None:
        form = await place_of_form(page)
        await form.locator("[data-phone] select").select_option("PL")

    assert held(await drive(components().ref, work, tmp_path))["phone"] == ""


@pytest.mark.browser
async def test_a_late_form_takes_a_text_when_the_focus_leaves(tmp_path: Path) -> None:
    subject = components(late=True)
    form = subject.form
    names = ("given_name", "family_name", "email")
    given_name, family_name, email = (named(form.field(key).name) for key in names)

    async def work(page: Page, base: str) -> None:
        place = await place_of_form(page)
        value = "(name) => document.getElementById('application').elements[name].value"
        await place.fill(given_name, "Ada")
        assert await place.evaluate(value, form.field("given_name").name) == ""
        await place.locator(email).evaluate("(input) => { input.value = 'ada@example.com'; }")
        await place.locator(family_name).press_sequentially("Lovelace")
        assert await place.evaluate(value, form.field("given_name").name) == "Ada"

    left = held(await drive(subject.ref, work, tmp_path))

    assert left["given_name"] == "Ada"
    # The run ended with the focus still in this field.
    assert left["family_name"] == "Lovelace"
    # Written by a script that never touched the field, so the form knows nothing about it.
    assert left["email"] == ""


@pytest.mark.browser
@pytest.mark.parametrize("framed", [False, True])
async def test_the_last_change_is_on_record_wherever_the_form_sits(
    tmp_path: Path, framed: bool
) -> None:
    subject = components(framed=framed, late=True)
    given_name = named(name_of(subject, "given_name"))

    async def work(page: Page, base: str) -> None:
        await (await place_of_form(page)).fill(given_name, "Ada")

    assert held(await drive(subject.ref, work, tmp_path))["given_name"] == "Ada"


@pytest.mark.browser
async def test_taking_an_answer_back_takes_the_follow_up_with_it(tmp_path: Path) -> None:
    subject = components()
    first = subject.form.field("needs_visa_sponsorship")
    second = subject.form.field("permit_expiry")

    async def work(page: Page, base: str) -> None:
        place = await place_of_form(page)
        yes = place.locator(f'form-question[name="{first.name}"] button').first
        question = place.locator(f'form-question[name="{second.name}"]')
        await expect(question).to_be_hidden()
        async with on_record(page, first.name, first.options[0].value):
            await yes.click()
        await expect(yes).to_have_attribute("aria-pressed", "true")
        await expect(question).to_be_visible()
        async with on_record(page, second.name, "2028-05-01"):
            await place.fill(named(second.name), "2028-05-01")
        await page.reload()
        place = await place_of_form(page)
        yes = place.locator(f'form-question[name="{first.name}"] button').first
        await expect(place.locator(named(second.name))).to_have_value("2028-05-01")
        await yes.click()
        await expect(yes).to_have_attribute("aria-pressed", "false")
        await expect(place.locator(f'form-question[name="{second.name}"]')).to_be_hidden()

    result = await drive(subject.ref, work, tmp_path)

    left = held(result)
    assert (left["needs_visa_sponsorship"], left["permit_expiry"]) == ("", "")
    assert "2028-05-01" in [event.value for event in result.events]
