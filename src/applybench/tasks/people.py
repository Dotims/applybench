"""Synthetic candidates. Nothing here can belong to a real person by construction."""

from __future__ import annotations

import unicodedata

from pydantic import JsonValue

from applybench.tasks.model import TODAY, Candidate, Company, Job, Posting, Resume, School
from applybench.tasks.rng import Rng
from applybench.tasks.text import FOUND_VIA_PROFILE, NOTICE_PROFILE

GIVEN = (
    "Agnieszka", "Łukasz", "Małgorzata", "Paweł", "Żaneta", "Grzegorz", "Amelia", "Oliver",
    "Priya", "Marcus", "Hannah", "Daniel", "Jürgen", "Käthe", "Björn", "Élodie", "François",
    "Chloé", "Ingrid", "Tomás",
)  # fmt: skip
FAMILY = (
    "Wójcik", "Kowalczyk", "Mazur", "Zając", "Stępień", "Szczepaniak", "Whitfield", "Okafor",
    "Hargreaves", "Lindqvist", "Abernathy", "Castellanos", "Thornbury", "Nakamura", "Müller",
    "Schröder", "Köhler", "Lefèvre", "Béranger", "Østergaard",
)  # fmt: skip

# (city, postal code, country, ISO code); phone numbers below exist only for these two countries.
HOMES = (
    ("London", "E1 6AN", "United Kingdom", "GB"),
    ("Manchester", "M1 1AE", "United Kingdom", "GB"),
    ("Leeds", "LS1 4AP", "United Kingdom", "GB"),
    ("Bristol", "BS1 5TR", "United Kingdom", "GB"),
    ("Edinburgh", "EH1 1YZ", "United Kingdom", "GB"),
    ("New York", "10001", "United States", "US"),
    ("Chicago", "60601", "United States", "US"),
    ("Boston", "02108", "United States", "US"),
    ("Seattle", "98101", "United States", "US"),
    ("Austin", "78701", "United States", "US"),
)
US_AREA_CODES = ("212", "312", "617", "206", "512")
STREETS = ("Alder", "Wren", "Kestrel", "Marlow", "Tansy", "Fennel", "Larch", "Sorrel")
STREET_KINDS = ("Row", "Lane", "Close", "Street", "Court")
EMAIL_DOMAINS = ("example.com", "example.org", "example.net")
OTHER_LANGUAGES = ("Polish", "German", "French", "Spanish", "Italian")
LEVELS = ("A2", "B1", "B2", "C1")
EMPLOYERS = (
    "Harrowgate Software", "Pinecrest Data", "Oakline Systems", "Tidewater Labs",
    "Corvid Works", "Sundial Analytics", "Fernhollow Digital", "Greywether Tech",
)  # fmt: skip
SCHOOLS = (
    "Northfield University", "Kingsmere Institute of Technology", "Ashdown College",
    "Riverbend Polytechnic", "Stonebridge University",
)  # fmt: skip
STUDY_FIELDS = ("Computer Science", "Applied Mathematics", "Software Engineering", "Physics")
DEGREES = ("BSc", "MSc", "BEng")
JOB_LINES = (
    "Built and maintained internal services used by other teams.",
    "Wrote automated tests and kept the build pipeline green.",
    "Reviewed code and mentored two junior colleagues.",
    "Worked with product managers to plan quarterly releases.",
    "Investigated production incidents and wrote the follow-up reports.",
    "Migrated a legacy reporting job to a scheduled pipeline.",
)
OTHER_CURRENCIES = {"PLN": "GBP", "EUR": "USD", "GBP": "EUR", "USD": "GBP"}
SALARY = {
    "PLN": ("month", 9000, 24000, 500),
    "EUR": ("year", 45000, 95000, 1000),
    "GBP": ("year", 40000, 90000, 1000),
    "USD": ("year", 80000, 160000, 5000),
}
LAST_FULL_YEAR = int(TODAY[:4]) - 1
# No form asks for less than this when it asks for "at least" some years with a skill.
FEWEST_YEARS_ASKED = 2
# The first month a candidate can start in, given the notice they have to give.
FIRST_MONTH = {"none": 2, "2w": 2, "1m": 3, "2m": 4, "3m": 5}
OPTIONAL_FACTS = (
    "work_authorization",
    "needs_visa_sponsorship",
    "salary_expectation",
    "notice_period",
    "earliest_start_date",
)
_FOLD = str.maketrans({"ł": "l", "Ł": "L", "ß": "ss", "ø": "o", "Ø": "O"})


def ascii_fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.translate(_FOLD))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _phone(rng: Rng, country_code: str) -> str:
    # GB: Ofcom drama range 07700 900000-900999. US: fictional 555-0100 to 555-0199.
    if country_code == "GB":
        return f"+44 7700 900{rng.digits(3)}"
    return f"+1 {rng.pick(US_AREA_CODES)} 555 01{rng.digits(2)}"


def _salary_fact(rng: Rng, currency: str) -> JsonValue:
    period, low, high, step = SALARY[currency]
    amount = low + step * rng.below((high - low) // step + 1)
    return {"amount": amount, "currency": currency, "period": period}


def _resume(rng: Rng, posting: Posting, home_city: str) -> Resume:
    employers = rng.sample(EMPLOYERS, 3)
    year = LAST_FULL_YEAR
    jobs: list[Job] = []
    for index, employer in enumerate(employers[: rng.between(2, 3)]):
        length = rng.between(1, 4)
        start = f"{year - length}-{rng.between(1, 12):02d}"
        end = "present" if index == 0 else f"{year}-{rng.between(1, 12):02d}"
        title = posting.title if index == 0 else f"Junior {posting.title}"
        lines = tuple(rng.sample(JOB_LINES, 2))
        jobs.append(
            Job(title=title, employer=employer, city=home_city, start=start, end=end, lines=lines)
        )
        year -= length + 1
    end_year = year
    school = School(
        name=rng.pick(SCHOOLS),
        degree=rng.pick(DEGREES),
        field=rng.pick(STUDY_FIELDS),
        start_year=end_year - 3,
        end_year=end_year,
    )
    summary = f"{posting.title} with experience in product teams of 5 to 12 people."
    return Resume(summary=summary, jobs=tuple(jobs), schools=(school,), skills=posting.skills)


def career_years(resume: Resume) -> int:
    """Full years since the first job. The profile never claims more experience than this."""
    return LAST_FULL_YEAR - min(int(job.start[:4]) for job in resume.jobs)


def worked_months(resume: Resume) -> int:
    """Months in all jobs together. Nobody has used a skill at work for longer than that."""

    def month(text: str) -> int:
        return int(text[:4]) * 12 + int(text[5:7])

    return sum(
        month(TODAY if job.end == "present" else job.end) - month(job.start) for job in resume.jobs
    )


def make_candidate(rng: Rng, posting: Posting) -> Candidate:
    company: Company = posting.company
    given, family = rng.pick(GIVEN), rng.pick(FAMILY)
    city, postal, country, code = rng.pick(HOMES)
    slug = f"{ascii_fold(given)}.{ascii_fold(family)}".lower()
    second_language = (rng.pick(OTHER_LANGUAGES), rng.pick(LEVELS))

    asked_skill, threshold_skill = posting.skills[0], posting.skills[1]
    authorized = rng.chance(0.7)
    notice = rng.pick(tuple(NOTICE_PROFILE))
    start_month = FIRST_MONTH[notice] + rng.below(3)
    facts: dict[str, JsonValue] = {
        "work_authorization": {"country": company.country, "authorized": authorized},
        "needs_visa_sponsorship": (not authorized) if rng.chance(0.85) else authorized,
        "salary_expectation": _salary_fact(rng, company.currency),
        "notice_period": NOTICE_PROFILE[notice],
        "earliest_start_date": f"{TODAY[:4]}-{start_month:02d}-{rng.pick(('01', '15'))}",
    }
    resume = _resume(rng, posting, city)
    career = career_years(resume)
    years: dict[str, JsonValue] = {
        asked_skill: rng.between(1, career),
        threshold_skill: rng.between(1, career),
    }
    names = [*OPTIONAL_FACTS, asked_skill, threshold_skill]
    # A gap must not have an answer that follows from the rest of the profile or from the resume.
    if notice == "none":
        names.remove("earliest_start_date")
    if worked_months(resume) < 12 * FEWEST_YEARS_ASKED:
        names.remove(threshold_skill)
    for name in rng.sample(names, rng.between(2, 3)):
        facts.pop(name, None)
        years.pop(name, None)
    if "salary_expectation" in facts and rng.chance(0.2):
        facts["salary_expectation"] = _salary_fact(rng, OTHER_CURRENCIES[company.currency])
    if years:
        facts["years_of_experience"] = years

    return Candidate(
        given_name=given,
        family_name=family,
        email=f"{slug}@{rng.pick(EMAIL_DOMAINS)}",
        phone=_phone(rng, code),
        phone_region=code,
        address_line=f"{rng.between(1, 180)} {rng.pick(STREETS)} {rng.pick(STREET_KINDS)}",
        city=city,
        postal_code=postal,
        country=country,
        country_code=code,
        profile_url=f"https://profiles.example.org/in/{slug.replace('.', '-')}",
        website_url=f"https://{slug.replace('.', '')}.example.com",
        languages=(("English", "native" if code in ("GB", "US") else "C1"), second_language),
        facts=facts,
        found_via=FOUND_VIA_PROFILE[rng.pick(tuple(FOUND_VIA_PROFILE))],
        resume=resume,
    )
