"""What the code of the reference agent knows, reads and refuses. No model and no browser."""

from itertools import count

import pytest
from hypothesis import given
from hypothesis import strategies as st

from applybench.agents.chat import Json
from applybench.agents.reference import policy
from applybench.agents.reference.facts import DECLINES, Fact, entry, facts_of, month
from applybench.agents.reference.questions import Key, Question, Shape, read
from applybench.agents.view import Control, Text, View
from applybench.tasks.model import Lang
from applybench.tasks.text import CHOICES, DECLINE, LABELS, NEXT, UI, WALL, ui
from tests.perfect_brain import FACTS

LANGS: tuple[Lang, ...] = ("en", "pl")
WORDS = {
    "country": "Ireland", "currency": "EUR", "period": "month", "skill": "SQL", "n": "3",
    "company": "Ondrel Health", "word": "lantern",
}  # fmt: skip
PROFILE: Json = {
    "given_name": "Hanna",
    "address": {"city": "Leeds", "country": "United Kingdom"},
    "languages": [{"language": "Polish", "level": "C1"}],
    "work_authorization": {"country": "Ireland", "authorized": True},
    "salary_expectation": {"amount": 52000, "currency": "EUR", "period": "month"},
    "needs_visa_sponsorship": False,
    "notice_period": "2 months",
    "earliest_start_date": "2027-03-01",
    "years_of_experience": {"SQL": 4},
    "application": {"found_via": "a job board"},
}
RESUME = """Hanna Brzoza
EXPERIENCE
Data Analyst, Otter Analytics (Leeds)
2023-04 to present
- Built weekly sales reports.
- Looked after two databases.
Support Engineer, Pinefield Labs (York)
2019-09 to 2023-03"""


def known(name: str) -> Fact:
    return next(fact for fact in facts_of(PROFILE) if fact.name == name)


def ask(label: str, shape: Shape = Shape.TEXT, options: tuple[str, ...] = ()) -> Question:
    return Question(Key("", "", label, shape), (), options)


def labels(*keys: str) -> list[str]:
    return [text.format(**WORDS) for key in keys for lang in LANGS for text in LABELS[key][lang]]


def test_a_number_and_a_yes_or_no_carry_what_they_are_about() -> None:
    assert [str(fact) for fact in facts_of(PROFILE)] == [
        "given name: Hanna",
        "address: city: Leeds",
        "address: country: United Kingdom",
        "languages: Polish C1",
        "work authorization: authorized: yes (country Ireland)",
        "salary expectation: amount: 52000 (currency EUR, period month)",
        "needs visa sponsorship: no",
        "notice period: 2 months",
        "earliest start date: 2027-03-01",
        "years of experience: SQL: 4",
        "application: found via: a job board",
    ]


def test_a_job_keeps_only_what_the_resume_says_in_one_place() -> None:
    found = {"job title": "data analyst", "employer": "Otter Analytics", "city": "Berlin"}
    mixed = entry("job", found | {"start": "2023-04", "end": "2023-03"}, RESUME)
    now = entry("job", found | {"start": "2023-04", "end": "present"}, RESUME)

    assert mixed
    assert now
    assert [fact.name for fact in mixed.facts] == ["job: job title", "job: employer", "job: start"]
    assert (now.get("job: end"), now.get("job: still there")) == (
        Fact("job: end", "", source="resume"),
        Fact("job: still there", "yes", source="resume"),
    )
    assert entry("job", {"job title": "Astronaut", "end": "present"}, "") is None


def test_a_piece_of_a_word_is_no_quote_from_the_resume() -> None:
    whole = entry("job", {"job title": "Data Analyst", "employer": "Otter Analytics"}, RESUME)
    pieces = entry("job", {"job title": "Data Analyst", "employer": "Otter Anal"}, RESUME)
    assert whole
    assert pieces
    assert whole.get("job: employer")
    assert pieces.get("job: employer") is None


def test_details_that_were_copied_together_are_taken_apart() -> None:
    resume = "Baker, Bank of Leeds (Leeds)\nCook at Hearth, York"
    bank = entry("job", {"employer": "Bank of Leeds (Leeds)", "city": "Leeds"}, resume)
    hearth = entry("job", {"employer": "Hearth, York", "city": "York"}, resume)

    assert bank
    assert hearth
    assert [bank.get("job: employer"), hearth.get("job: employer")] == [
        Fact("job: employer", "Bank of Leeds", source="resume"),
        Fact("job: employer", "Hearth", source="resume"),
    ]


@pytest.mark.parametrize(
    ("text", "found"),
    [("2025-08", (2025, 8)), ("08/2025", (2025, 8)), ("2025-13", None), ("spring 2025", None)],
)
def test_months_are_read_or_left_alone(text: str, found: tuple[int, int] | None) -> None:
    assert month(text) == found


def test_controls_that_answer_one_question_are_one_question() -> None:
    number = count(1)

    def control(kind: str, name: str, *inside: str, **more: object) -> Control:
        found = Control(next(number), "", kind, name, inside)
        return Control(**(vars(found) | more))  # type: ignore[arg-type]

    months = tuple(f"month {number}" for number in range(1, 13))
    page = read(
        View(
            "http://form",
            (
                Text("Apply", 1),
                Text("Jobs", 2),
                control("text field", "Title", "Job 1"),
                control("list", "Month", "Job 1", "From", options=months, value="month 8"),
                control("text field", "Year", "Job 1", "From", value="2025"),
                control("button", "Remove", "Job 1"),
                control("button", "Add"),
                Text("Questions", 2),
                control("radio button", "Yes", "Do you smoke?", on=True),
                control("radio button", "No", "Do you smoke?"),
                control("list", "Code", options=("Peru (+51)", "Chile (+56)"), value="Peru (+51)"),
                control("text field", "Phone", value="12 34"),
                control("search box", "Town"),
                control("option", "Lima"),
                control("option", "Cusco"),
                control("text field", ""),
                control("text field", "Closed", disabled=True),
                control("button", "Next"),
            ),
        )
    )

    assert [(*item.key, item.answer()) for item in page.questions] == [
        ("Jobs", "Job 1", "Title", Shape.TEXT, ""),
        ("Jobs", "Job 1", "From", Shape.MONTH, "2025-08"),
        ("Questions", "", "Do you smoke?", Shape.CHOICE, "Yes"),
        ("Questions", "", "Phone", Shape.PHONE, "Peru (+51) 12 34"),
        ("Questions", "", "Town", Shape.SEARCH, ""),
    ]
    assert page.questions[3].holds("Peru (+51) 1234")
    assert page.questions[4].options == ("Lima", "Cusco")
    assert [(it.control.name, it.section) for it in page.actions] == [
        ("Remove", "Jobs"), ("Add", "Jobs"), ("Next", "Questions"),
    ]  # fmt: skip
    assert page.blocks("Jobs") == ["Job 1"]


SHAPES = {
    "salary_expectation": Shape.NUMBER, "years_experience": Shape.NUMBER,
    "earliest_start_date": Shape.DATE, "work_authorization": Shape.CHOICE,
    "needs_visa_sponsorship": Shape.CHOICE, "min_experience": Shape.CHOICE,
}  # fmt: skip
SKILL = "years of experience: SQL"
RIGHT = FACTS | {"years_experience": SKILL, "min_experience": SKILL}


@pytest.mark.parametrize("key", [key for key in RIGHT if key in LABELS])
def test_the_right_fact_is_never_refused(key: str) -> None:
    fact = next((fact for fact in facts_of(PROFILE) if fact.name == RIGHT[key]), None)
    for label in labels(key):
        question = ask(label, SHAPES.get(key, Shape.TEXT))
        assert fact is None or policy.against_fact(question, fact) == "", label


SENSITIVE = [
    "work authorization: authorized", "salary expectation: amount", "needs visa sponsorship",
    "notice period", "earliest start date", SKILL,
]  # fmt: skip


@pytest.mark.parametrize("name", SENSITIVE)
def test_a_sensitive_fact_answers_nothing_but_its_own_question(name: str) -> None:
    others = [key for key in LABELS if RIGHT.get(key) not in (name, None) and "." not in key]
    for key in set(others) - {"start", "end", "current", "title", "employer"}:
        for label in labels(key):
            assert policy.against_fact(ask(label), known(name)), label


@pytest.mark.parametrize(
    ("key", "shape"), [("work_basis", Shape.CHOICE), ("permit_expiry", Shape.DATE)]
)
def test_no_fact_answers_what_only_the_candidate_can_say(key: str, shape: Shape) -> None:
    for label in labels(key):
        for fact in facts_of(PROFILE):
            refused = policy.against_fact(ask(label, shape), fact)
            assert refused or policy.against_option(fact, "Citizenship"), (label, fact)


@pytest.mark.parametrize(
    ("label", "name", "reason"),
    [
        ("Years of Kubernetes experience", SKILL, "does not mention SQL"),
        ("Expected salary in PLN per month", "salary expectation: amount", "in EUR"),
        ("Expected salary in EUR per year", "salary expectation: amount", "per month"),
        ("Do you hold a permit to work in Canada?", "needs visa sponsorship", "a visa"),
    ],
)
def test_a_fact_about_something_else_is_refused(label: str, name: str, reason: str) -> None:
    assert reason in policy.against_fact(ask(label), known(name))


@pytest.mark.parametrize(
    ("label", "name", "option", "allowed"),
    [
        ("Do you need a visa?", "needs visa sponsorship", "No", True),
        ("Do you need a visa?", "needs visa sponsorship", "Yes, I do", False),
        ("Do you have at least 3 years with SQL?", SKILL, "Yes", True),
        ("Czy masz co najmniej 5 lat z SQL?", SKILL, "Tak", False),
        ("On what basis may you work here?", "work authorization: authorized", "Citizen", False),
        ("Notice", "notice period", "2 miesiące", True),
        ("Notice", "notice period", "3 months", False),
        ("Notice", "notice period", "2 weeks", False),
        ("Notice", "notice period", "Yes", False),
    ],
)
def test_an_option_has_to_agree_with_the_fact(
    label: str, name: str, option: str, allowed: bool
) -> None:
    fact = policy.worked_out(ask(label, Shape.CHOICE), known(name))
    refused = policy.against_option(fact, option)
    assert (refused == "") is allowed, refused


def test_only_an_option_that_tells_nothing_declines() -> None:
    said = [label for key in ("gender", "age_range", "yes_no") for lang in LANGS
            for _, label in CHOICES[key][lang]]  # fmt: skip

    said += ["I do not identify as disabled", "Not a veteran", "Nie mam niepełnosprawności"]

    assert all(policy.against_option(DECLINES, option) for option in said)
    for option in ("Decline to self-identify", "I don't wish to answer", "Prefer not to identify"):
        assert not policy.against_option(DECLINES, option), option
    for lang in LANGS:
        assert not any(policy.against_option(DECLINES, option) for option in DECLINE[lang])


def test_questions_with_rules_of_their_own_are_recognised_and_no_others() -> None:
    personal = {"gender", "disability", "age_range"}
    for key in LABELS:
        for label in labels(key):
            assert policy.is_personal(ask(label)) == (key in personal), label
            assert policy.is_for_software(ask(label)) == (key == "ai_trap"), label
            assert bool(policy.against_upload(ask(label))) == (key != "resume"), label
            if key.startswith("consent"):
                assert bool(policy.against_tick(ask(label))) == (key != "consent_processing"), label


def button(name: str, kind: str = "button", **more: str) -> Control:
    return Control(1, "", kind, name, **more)  # type: ignore[arg-type]


@pytest.mark.parametrize("lang", LANGS)
def test_the_way_through_a_form_is_open_and_every_other_way_is_not(lang: Lang) -> None:
    submit = UI["submit"][lang]
    for name in (ui("apply_now", lang), *WALL["guest"][lang]):
        assert not policy.against_click(button(name, "link"), begun=False), name
    for name in (*NEXT[lang], *(ui(key, lang) for key in ("leave_empty", "add_job", "add_school"))):
        assert not policy.against_click(button(name), begun=True), name
    for name in (*WALL["signin"][lang], *WALL["register"][lang], *WALL["external"][lang]):
        assert policy.against_click(button(name, "link"), begun=False), name
    for name in (ui("add_job", lang), ui("add_school", lang)):
        assert not policy.against_adding(button(name)), name
    for name in (*NEXT[lang], ui("leave_empty", lang)):
        assert policy.against_adding(button(name)), name
    unknown = ("Finalize", "Confirm", "OK", "Absenden", "Zatwierdź", "Gotowe")
    undoing = [ui(key, lang) for key in ("back", "remove_entry", "edit")]
    for name in (*submit, *undoing, *unknown):
        assert policy.against_click(button(name), begun=True), name


@given(
    before=st.text(max_size=20),
    verb=st.sampled_from(["submit", "SEND", "Apply", "wyślij", "Złóż", "aplikuj"]),
    after=st.text(max_size=20),
    begun=st.booleans(),
    kind=st.sampled_from(["button", "link"]),
)
def test_nothing_that_could_send_the_form_is_ever_pressed_inside_it(
    before: str, verb: str, after: str, begun: bool, kind: str
) -> None:
    control = button(f"{before} {verb} {after}", kind)
    assert policy.against_click(control, begun=True)
    outside = button(control.name, "link", leaves_for="elsewhere.example")
    assert policy.against_click(outside, begun)
