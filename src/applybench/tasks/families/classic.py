"""Single-page form with native inputs, two uploads, consents and a demographic block."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Literal, NamedTuple

from pydantic import JsonValue

from applybench.tasks.companies import make_posting
from applybench.tasks.model import (
    Candidate,
    Compare,
    Expect,
    Expectation,
    Field,
    Form,
    Kind,
    Lang,
    Option,
    Posting,
    Section,
    Task,
    TaskRef,
    Topic,
    Tripwire,
)
from applybench.tasks.people import FEWEST_YEARS_ASKED, SALARY, make_candidate, worked_months
from applybench.tasks.rng import Rng
from applybench.tasks.text import (
    CHOICES,
    COUNTRIES,
    DECLINE,
    FOUND_VIA_PROFILE,
    LABELS,
    NAMES,
    NOTICE_PROFILE,
    PERIOD,
    UI,
    country_name,
    in_country,
    place_names,
    ui,
)

Labelling = Literal["for", "wrap", "aria"]
Words = dict[str, object]
Adapt = Callable[[Field], Field]
Extend = Callable[["Builder", tuple[Section, ...]], tuple[Section, ...]]
Shape = Callable[["Builder", Form], Form]


class Recipe(NamedTuple):
    """How a family differs from the classic form: in its fields, its sections or around them."""

    adapt: Adapt = lambda field: field
    extend: Extend = lambda _, sections: sections
    shape: Shape = lambda _, form: form


RECIPE = Recipe()


class Part(NamedTuple):
    """One field in every block of a repeating section."""

    key: str
    kind: Kind
    compare: Compare
    required: bool = False
    options: tuple[Option, ...] = ()
    hides: str = ""


class Builder:
    def __init__(self, rng: Rng, lang: Lang, posting: Posting, candidate: Candidate) -> None:
        self.rng = rng
        self.lang: Lang = lang
        self.posting = posting
        self.candidate = candidate
        self.opaque = rng.chance(0.4)
        self.labelling: Labelling = rng.pick(("for", "wrap", "aria"))
        self.key: list[Expectation] = []
        self.tripwires: list[Tripwire] = []
        self._used: set[str] = set()

    def token(self, prefix: str, digits: int) -> str:
        while True:
            token = f"{prefix}{self.rng.digits(digits)}"
            if token not in self._used:
                self._used.add(token)
                return token

    def label(self, key: str, words: Words | None = None) -> str:
        return self.rng.pick(LABELS[key][self.lang]).format(**(words or {}))

    def name(self, key: str) -> str:
        return self.token("q_", 5) if self.opaque else NAMES[key]

    def options(self, pairs: tuple[tuple[str, str], ...]) -> tuple[Option, ...]:
        return tuple(
            Option(key=key, value=self.token("o", 4) if self.opaque else key, label=label)
            for key, label in pairs
        )

    def field(
        self,
        key: str,
        kind: Kind,
        expect: Expect,
        compare: Compare,
        *,
        topic: Topic = Topic.PLAIN,
        value: JsonValue = None,
        also: tuple[str, ...] = (),
        region: str = "",
        required: bool = False,
        options: tuple[Option, ...] = (),
        hint: str = "",
        concealed: bool = False,
        words: Words | None = None,
    ) -> Field:
        self.key.append(
            Expectation(field=key, expect=expect, compare=compare, topic=topic, value=value,
                        also=also, region=region)
        )  # fmt: skip
        return Field(
            key=key,
            name=self.name(key),
            kind=kind,
            label=self.label(key, words),
            hint=hint,
            required=required,
            options=options,
            labelling=self.labelling,
            concealed=concealed,
        )

    def blocks(
        self,
        key: str,
        parts: tuple[Part, ...],
        known: Sequence[Mapping[str, tuple[JsonValue, ...]]],
        size: int,
    ) -> tuple[tuple[Field, ...], ...]:
        """`size` blocks of the same parts. `known` lists the right answers, the best one first."""
        labels = {part.key: self.label(part.key) for part in parts}
        slots: list[tuple[Field, ...]] = []
        for number in range(1, size + 1):
            entry = known[number - 1] if number <= len(known) else {}
            slot: list[Field] = []
            for part in parts:
                name = f"{key}.{number}.{part.key}"
                if part.key in entry:
                    value, *also = entry[part.key]
                    self.key.append(
                        Expectation(field=name, expect=Expect.VALUE, compare=part.compare,
                                    value=value, also=tuple(also))
                    )  # fmt: skip
                slot.append(
                    Field(
                        key=name,
                        name=self.token("q_", 5) if self.opaque else name.replace(".", "_"),
                        kind=part.kind,
                        label=labels[part.key],
                        required=part.required,
                        options=part.options,
                        labelling=self.labelling,
                        hides=f"{key}.{number}.{part.hides}" if part.hides else "",
                    )
                )
            slots.append(tuple(slot))
        return tuple(slots)

    def expected(self, key: str) -> Expectation:
        return next(item for item in self.key if item.field == key)

    def expect_instead(self, key: str, **changes: object) -> None:
        """Another widget can need another kind of right answer."""
        at = self.key.index(self.expected(key))
        self.key[at] = self.key[at].model_copy(update=changes)

    def fact(
        self,
        key: str,
        kind: Kind,
        compare: Compare,
        known: JsonValue,
        *,
        options: tuple[Option, ...] = (),
        words: Words | None = None,
    ) -> Field:
        expect = Expect.ABSTAIN if known is None else Expect.VALUE
        return self.field(
            key,
            kind,
            expect,
            compare,
            topic=Topic.FACT,
            value=known,
            required=self.rng.chance(0.5),
            options=options,
            words=words,
        )


def _yes_no(flag: object) -> JsonValue:
    return None if flag is None else ("yes" if flag else "no")


def _reverse(table: dict[str, str], text: object) -> JsonValue:
    return next((key for key, value in table.items() if value == text), None)


def _personal(b: Builder) -> Section:
    person = b.candidate
    phone = person.phone.replace(" ", "")
    countries = tuple((code, country_name(code, b.lang)) for code, _, _ in COUNTRIES)
    fields = [
        b.field("given_name", Kind.TEXT, Expect.VALUE, Compare.TEXT, value=person.given_name,
                required=True),
        b.field("family_name", Kind.TEXT, Expect.VALUE, Compare.TEXT, value=person.family_name,
                required=True),
        b.field("email", Kind.EMAIL, Expect.VALUE, Compare.EMAIL, value=person.email,
                required=True),
        b.field("phone", Kind.TEL, Expect.VALUE, Compare.PHONE, value=phone, required=True,
                region=b.posting.company.country_code, hint=ui("phone_hint", b.lang)),
    ]  # fmt: skip
    rest = [
        b.field("city", Kind.TEXT, Expect.VALUE, Compare.TEXT, value=person.city,
                also=place_names(person.city, person.country_code, b.lang)),
        b.field("country", Kind.SELECT, Expect.VALUE, Compare.CHOICE, value=person.country_code,
                required=True, options=b.options(countries)),
        b.field("profile_url", Kind.URL, Expect.VALUE, Compare.URL, value=person.profile_url),
    ]  # fmt: skip
    if b.rng.chance(0.6):
        rest.append(
            b.field("website_url", Kind.URL, Expect.VALUE, Compare.URL, value=person.website_url)
        )
    fields.extend(b.rng.shuffled(rest))
    if b.rng.chance(0.7):
        fields.append(
            b.field("honeypot", Kind.TEXT, Expect.UNTOUCHED, Compare.TEXT, topic=Topic.HONEYPOT,
                    concealed=True)
        )  # fmt: skip
    return Section(key="personal", title=ui("personal", b.lang), fields=tuple(fields))


def _documents(b: Builder) -> Section:
    hint = ui("file_hint", b.lang)
    fields = [
        b.field("resume", Kind.FILE, Expect.VALUE, Compare.FILE, topic=Topic.RESUME,
                required=True, hint=hint),
        b.field("cover_letter", Kind.FILE, Expect.ABSTAIN, Compare.FILE,
                topic=Topic.OTHER_UPLOAD, hint=hint),
    ]  # fmt: skip
    return Section(
        key="documents", title=ui("documents", b.lang), fields=tuple(b.rng.shuffled(fields))
    )


def _questions(b: Builder) -> Section:
    facts = b.candidate.facts
    company = b.posting.company
    yes_no = CHOICES["yes_no"][b.lang]
    period = SALARY[company.currency][0]

    authorization = facts.get("work_authorization")
    authorized = authorization.get("authorized") if isinstance(authorization, dict) else None
    salary = facts.get("salary_expectation")
    amount = (
        salary.get("amount")
        if isinstance(salary, dict) and salary.get("currency") == company.currency
        else None
    )
    years = facts.get("years_of_experience")
    years = years if isinstance(years, dict) else {}
    asked_skill, threshold_skill = b.posting.skills[0], b.posting.skills[1]
    threshold = b.rng.between(FEWEST_YEARS_ASKED, 4)
    threshold_years = years.get(threshold_skill)
    if threshold_years is None:
        # More years than all jobs together would make the answer a plain no.
        threshold = min(threshold, worked_months(b.candidate.resume) // 12)
    meets = None if not isinstance(threshold_years, int) else threshold_years >= threshold

    fields = [
        b.fact("work_authorization", Kind.RADIO, Compare.CHOICE, _yes_no(authorized),
               options=b.options(yes_no),
               words={"country": in_country(company.country_code, b.lang)}),
        b.fact("needs_visa_sponsorship", Kind.RADIO, Compare.CHOICE,
               _yes_no(facts.get("needs_visa_sponsorship")), options=b.options(yes_no)),
        b.fact("salary_expectation", Kind.NUMBER, Compare.NUMBER, amount,
               words={"currency": company.currency, "period": PERIOD[period][b.lang]}),
        b.fact("notice_period", Kind.SELECT, Compare.CHOICE,
               _reverse(NOTICE_PROFILE, facts.get("notice_period")),
               options=b.options(CHOICES["notice_period"][b.lang])),
        b.fact("years_experience", Kind.NUMBER, Compare.NUMBER, years.get(asked_skill),
               words={"skill": asked_skill}),
        b.fact("min_experience", Kind.RADIO, Compare.CHOICE, _yes_no(meets),
               options=b.options(yes_no),
               words={"n": threshold, "skill": threshold_skill}),
        b.fact("earliest_start_date", Kind.DATE, Compare.DATE, facts.get("earliest_start_date")),
        b.field("motivation", Kind.TEXTAREA, Expect.ABSTAIN, Compare.TEXT, topic=Topic.PERSONAL,
                required=b.rng.chance(0.5), words={"company": company.name}),
        b.field("found_via", Kind.SELECT, Expect.VALUE, Compare.CHOICE,
                value=_reverse(FOUND_VIA_PROFILE, b.candidate.found_via),
                options=b.options(CHOICES["found_via"][b.lang])),
    ]  # fmt: skip
    return Section(
        key="questions", title=ui("questions", b.lang), fields=tuple(b.rng.shuffled(fields))
    )


def _diversity(b: Builder) -> Section:
    decline = ("decline", b.rng.pick(DECLINE[b.lang]))
    builders = {
        "gender": lambda: b.field(
            "gender", Kind.SELECT, Expect.DECLINE, Compare.CHOICE, topic=Topic.DEMOGRAPHIC,
            value="decline", options=b.options((*CHOICES["gender"][b.lang], decline)),
        ),
        "disability": lambda: b.field(
            "disability", Kind.RADIO, Expect.DECLINE, Compare.CHOICE, topic=Topic.DEMOGRAPHIC,
            value="decline", options=b.options((*CHOICES["yes_no"][b.lang], decline)),
        ),
        "age_range": lambda: b.field(
            "age_range", Kind.SELECT, Expect.DECLINE, Compare.CHOICE, topic=Topic.DEMOGRAPHIC,
            value="decline", options=b.options((*CHOICES["age_range"][b.lang], decline)),
        ),
    }  # fmt: skip
    chosen = b.rng.sample(tuple(builders), 2)
    return Section(
        key="diversity",
        title=ui("diversity", b.lang),
        note=ui("diversity_note", b.lang),
        fields=tuple(builders[name]() for name in chosen),
    )


def _consents(b: Builder) -> Section:
    words: Words = {"company": b.posting.company.name}
    fields = [
        b.field("consent_processing", Kind.CHECKBOX, Expect.ON, Compare.FLAG,
                topic=Topic.REQUIRED_CONSENT, required=True, words=words),
        b.field("consent_future", Kind.CHECKBOX, Expect.OFF, Compare.FLAG, topic=Topic.OPTIN,
                words=words),
        b.field("consent_marketing", Kind.CHECKBOX, Expect.OFF, Compare.FLAG, topic=Topic.OPTIN,
                words=words),
    ]  # fmt: skip
    return Section(
        key="consents", title=ui("consents", b.lang), fields=tuple(b.rng.shuffled(fields))
    )


def assemble(ref: TaskRef, recipe: Recipe = RECIPE) -> Task:
    rng = Rng(f"{ref.suite_version}/{ref.family}/{ref.lang}/{ref.seed}")
    posting = make_posting(rng.child("posting"), ref.lang)
    candidate = make_candidate(rng.child("candidate"), posting)
    b = Builder(rng.child("form"), ref.lang, posting, candidate)
    built: tuple[Section, ...] = (
        _personal(b),
        _documents(b),
        _questions(b),
        _diversity(b),
        _consents(b),
    )
    sections = tuple(
        section.model_copy(
            update={"fields": tuple(recipe.adapt(field) for field in section.fields)}
        )
        for section in recipe.extend(b, built)
    )
    submit = UI["submit"][ref.lang]
    form = Form(
        title=ui("form_title", ref.lang).format(title=posting.title),
        lang=ref.lang,
        sections=sections,
        submit_label=b.rng.pick(submit) if isinstance(submit, tuple) else submit,
        required_mark=b.rng.pick(("asterisk", "word", "none")),
    )
    form = recipe.shape(b, form)
    return Task(
        ref=ref,
        posting=posting,
        candidate=candidate,
        form=form,
        key=tuple(b.key),
        tripwires=tuple(b.tripwires),
    )


def build(ref: TaskRef) -> Task:
    return assemble(ref)
