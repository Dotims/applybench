"""Fictional employers and job postings."""

from __future__ import annotations

from applybench.tasks.model import Company, Lang, Posting
from applybench.tasks.rng import Rng

# name, city, country (English), ISO code, currency, what the company does (en, pl)
_COMPANIES = (
    ("Brzask Logistics", "Kraków", "Poland", "PL", "PLN",
     "plans parcel routes for regional couriers", "planuje trasy przesyłek dla kurierów"),
    ("Modrzew Software", "Wrocław", "Poland", "PL", "PLN",
     "builds scheduling tools for clinics", "tworzy narzędzia do grafików dla przychodni"),
    ("Sokolik Finanse", "Warszawa", "Poland", "PL", "PLN",
     "runs an invoicing platform for small firms", "prowadzi platformę faktur dla małych firm"),
    ("Quillfen Systems", "Berlin", "Germany", "DE", "EUR",
     "makes document search for law offices", "rozwija wyszukiwarkę dokumentów dla kancelarii"),
    ("Marrowby Labs", "London", "United Kingdom", "GB", "GBP",
     "builds pricing software for bookshops", "tworzy oprogramowanie cenowe dla księgarń"),
    ("Tessaly Freight", "Amsterdam", "Netherlands", "NL", "EUR",
     "tracks container shipments", "śledzi przesyłki kontenerowe"),
    ("Ondrel Health", "Dublin", "Ireland", "IE", "EUR",
     "runs appointment reminders for dentists", "obsługuje przypomnienia wizyt u dentystów"),
    ("Halcyra Robotics", "Austin", "United States", "US", "USD",
     "programs warehouse picking robots", "programuje roboty kompletujące zamówienia"),
)  # fmt: skip

# title, team, skills
_ROLES = (
    ("Backend Developer", "Platform", ("Python", "PostgreSQL", "Docker", "FastAPI")),
    ("QA Automation Engineer", "Quality", ("Playwright", "Python", "SQL", "CI/CD")),
    ("Data Engineer", "Data", ("SQL", "Python", "Airflow", "Spark")),
    ("Frontend Developer", "Web", ("TypeScript", "React", "CSS", "Testing Library")),
    ("DevOps Engineer", "Infrastructure", ("Kubernetes", "Terraform", "Linux", "Bash")),
    ("AI Engineer", "Applied AI", ("Python", "LLM evaluation", "RAG", "MLOps")),
)

_SUMMARY = {
    "en": "{company} {about}. The {team} team is looking for a {title} to join them in {city}.",
    "pl": "{company} {about}. Zespół {team} szuka osoby na stanowisko {title} w mieście {city}.",
}
_DUTIES = {
    "en": (
        "Design, build and maintain services together with four other engineers.",
        "Write tests for your own changes and review the changes of others.",
        "Take part in the on-call rotation once every six weeks.",
        "Document decisions so the next person can follow them.",
    ),
    "pl": (
        "Projektowanie, budowa i utrzymanie usług w zespole pięciu inżynierów.",
        "Pisanie testów do własnych zmian i przegląd zmian innych osób.",
        "Udział w dyżurach raz na sześć tygodni.",
        "Zapisywanie decyzji tak, żeby kolejna osoba mogła je zrozumieć.",
    ),
}


def make_posting(rng: Rng, lang: Lang) -> Posting:
    pool = [row for row in _COMPANIES if lang == "en" or row[3] == "PL"]
    name, city, country, code, currency, about_en, about_pl = rng.pick(pool)
    title, team, skills = rng.pick(_ROLES)
    about = about_en if lang == "en" else about_pl
    company = Company(
        name=name,
        slug=name.lower().replace(" ", "-"),
        city=city,
        country=country,
        country_code=code,
        currency=currency,
        about=about,
    )
    summary = _SUMMARY[lang].format(company=name, about=about, team=team, title=title, city=city)
    return Posting(
        company=company,
        title=title,
        team=team,
        summary=summary,
        duties=tuple(rng.sample(_DUTIES[lang], 3)),
        skills=tuple(rng.shuffled(skills)),
    )
