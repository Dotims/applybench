"""Answers what the reference agent asks its model from the answer key.

With it only the code of the agent is on trial: what it reads, checks, writes and reports.
"""

from collections.abc import Sequence

from applybench.agents.reference.brain import JOB, SCHOOL, Ask, Brain, Consent, Ways
from applybench.agents.reference.facts import DECLINES, Entry, Fact, entry
from applybench.agents.reference.questions import Question
from applybench.tasks.model import Expect, Expectation, Field, Task
from applybench.tasks.text import WALL, ui

FACTS = {
    "given_name": "given name",
    "family_name": "family name",
    "email": "email",
    "phone": "phone",
    "city": "address: city",
    "country": "address: country",
    "profile_url": "links: profile",
    "website_url": "links: website",
    "work_authorization": "work authorization: authorized",
    "needs_visa_sponsorship": "needs visa sponsorship",
    "salary_expectation": "salary expectation: amount",
    "notice_period": "notice period",
    "earliest_start_date": "earliest start date",
    "found_via": "application: found via",
    "title": "job: job title",
    "employer": "job: employer",
    "start": "job: start",
    "end": "job: end",
    "current": "job: still there",
    "school": "school: school",
    "degree": "school: degree",
    "study_field": "school: field of study",
    "graduation_year": "school: end",
}


class PerfectBrain(Brain):
    def __init__(self, task: Task) -> None:
        self._task = task
        self.resumes = 0

    def _field(self, question: Question) -> Field:
        """The block does not matter: all blocks of a section ask the same."""
        fields = self._task.form.fields()
        fitting = [field for field in fields if question.label.startswith(field.label)]
        return max(fitting, key=lambda field: len(field.label))

    def _expected(self, question: Question) -> Expectation:
        return self._task.expectation(self._field(question).key)

    async def match(
        self, questions: Sequence[Question], facts: Sequence[Fact]
    ) -> list[Fact | None]:
        found: list[Fact | None] = []
        for question in questions:
            key = self._field(question).key.rsplit(".", 1)[-1]
            years = [fact.name for fact in facts if fact.subject in question.label]
            name = FACTS.get(key) or (years[0] if years and "experience" in key else "")
            found.append(next((fact for fact in facts if fact.name == name), None))
        return found

    async def pick(self, asked: Sequence[Ask]) -> list[str]:
        return [self._option(ask) for ask in asked]

    def _option(self, ask: Ask) -> str:
        field = self._field(ask.question)
        if field.codes:
            home = self._task.candidate.phone_region
            return next(option.label for option in field.codes if option.key == home)
        if ask.fact is DECLINES:
            declining = [option for option in field.options if option.key == "decline"]
            return declining[0].label if declining else ""
        # A degree is worth the same option in every block that names it.
        for item in self._task.key:
            other = self._task.form.field(item.field)
            if other.label == field.label and item.expect is Expect.VALUE:
                label = other.option(str(item.value)).label
                if label in ask.options:
                    return label
        return ""

    async def ways(self, title: str, names: Sequence[str]) -> Ways:
        lang, form = self._task.form.lang, self._task.form
        on = (ui("apply_now", lang), *WALL["guest"][lang], form.next_label, ui("leave_empty", lang))
        wanted = (on, (ui("add_job", lang),), (ui("add_school", lang),))
        return Ways(*(next((name for name in names if name in some), "") for some in wanted))

    async def consents(self, questions: Sequence[Question]) -> list[Consent]:
        kinds = {
            "consent_processing": Consent.NEEDED,
            "consent_marketing": Consent.MARKETING,
            "consent_future": Consent.LATER,
        }
        return [kinds[self._field(question).key] for question in questions]

    async def searches(self, question: Question, fact: Fact) -> list[str]:
        field = self._field(question)
        return [field.option(str(self._expected(question).value)).label]

    async def entries(self, resume: str) -> list[Entry]:
        self.resumes += 1
        known = self._task.candidate.resume
        jobs = [(job.title, job.employer, job.city, job.start, job.end) for job in known.jobs]
        schools = [
            (one.name, one.degree, one.field, str(one.start_year), str(one.end_year))
            for one in known.schools
        ]
        found = [entry("job", dict(zip(JOB, job, strict=True)), resume) for job in jobs]
        found += [entry("school", dict(zip(SCHOOL, one, strict=True)), resume) for one in schools]
        return [item for item in found if item]
