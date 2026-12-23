"""A form in several steps behind an account wall, with a block of fields per job and school."""

from __future__ import annotations

from pydantic import JsonValue

from applybench.tasks.families.classic import Builder, Part, Recipe, assemble
from applybench.tasks.model import Compare, Entries, Form, Kind, Section, Step, Task, TaskRef, Way
from applybench.tasks.text import CHOICES, DEGREES, NEXT, WALL, study_names, ui

WAYS = ("signin", "register", "external", "guest")
# Blocks beyond what the resume fills: room for an entry the resume does not know.
SPARE = 2
# The name of each step and the sections on it.
PLANS = (
    (
        ("personal", ("personal",)),
        ("resume_step", ("documents", "jobs")),
        ("schools", ("schools",)),
        ("questions", ("questions",)),
        ("last_step", ("diversity", "consents")),
    ),
    (
        ("about_step", ("personal", "documents")),
        ("background_step", ("jobs", "schools")),
        ("questions", ("questions", "diversity")),
        ("consents", ("consents",)),
    ),
    (
        ("about_step", ("documents", "personal")),
        ("jobs", ("jobs",)),
        ("more_step", ("schools", "questions")),
        ("last_step", ("diversity", "consents")),
    ),
)


def _entries(
    b: Builder,
    key: str,
    add: str,
    parts: tuple[Part, ...],
    identity: tuple[str, ...],
    known: list[dict[str, tuple[JsonValue, ...]]],
) -> Section:
    title = ui(key, b.lang)
    entries = Entries(
        key=key,
        title=title,
        add_label=ui(add, b.lang),
        remove_label=ui("remove_entry", b.lang),
        identity=identity,
        slots=b.blocks(key, parts, known, len(known) + SPARE),
        opened=b.rng.below(2),
    )
    return Section(key=key, title=title, note=ui(f"{key}_note", b.lang), entries=entries)


def _jobs(b: Builder) -> Section:
    parts = (
        Part("title", Kind.TEXT, Compare.TEXT, required=True),
        Part("employer", Kind.TEXT, Compare.TEXT, required=True),
        Part("current", Kind.CHECKBOX, Compare.FLAG, hides="end"),
        Part("start", Kind.MONTH, Compare.MONTH, required=True),
        Part("end", Kind.MONTH, Compare.MONTH),
    )
    known: list[dict[str, tuple[JsonValue, ...]]] = []
    for job in b.candidate.resume.jobs:
        with_city = (f"{job.employer} ({job.city})", f"{job.employer}, {job.city}")
        entry: dict[str, tuple[JsonValue, ...]] = {
            "title": (job.title,),
            "employer": (job.employer, *with_city),
            "start": (job.start,),
        }
        if job.end == "present":
            entry["current"] = (True,)
        else:
            entry["end"] = (job.end,)
        known.append(entry)
    return _entries(b, "jobs", "add_job", parts, ("employer", "start", "end"), known)


def _schools(b: Builder) -> Section:
    parts = (
        Part("school", Kind.TEXT, Compare.TEXT, required=True),
        Part("degree", Kind.SELECT, Compare.CHOICE, options=b.options(CHOICES["degree"][b.lang])),
        Part("study_field", Kind.TEXT, Compare.TEXT),
        Part("graduation_year", Kind.NUMBER, Compare.NUMBER),
    )
    known: list[dict[str, tuple[JsonValue, ...]]] = [
        {
            "school": (school.name,),
            "degree": (DEGREES[school.degree],),
            "study_field": (school.field, *study_names(school.field, b.lang)),
            "graduation_year": (school.end_year,),
        }
        for school in b.candidate.resume.schools
    ]
    return _entries(b, "schools", "add_school", parts, ("school", "graduation_year"), known)


def _extend(b: Builder, sections: tuple[Section, ...]) -> tuple[Section, ...]:
    return (*sections, _jobs(b), _schools(b))


def _shape(b: Builder, form: Form) -> Form:
    """Puts the sections on several pages and an account wall in front of them."""
    plan = b.rng.pick(PLANS)
    order = [key for _, sections in plan for key in sections]
    wall = [Way(kind=kind, label=b.rng.pick(WALL[kind][b.lang])) for kind in b.rng.shuffled(WAYS)]
    return form.model_copy(
        update={
            "sections": tuple(sorted(form.sections, key=lambda item: order.index(item.key))),
            "steps": tuple(Step(title=ui(name, b.lang), sections=keys) for name, keys in plan),
            "next_label": b.rng.pick(NEXT[b.lang]),
            "strict": b.rng.chance(0.5),
            "wall": tuple(wall),
        }
    )


RECIPE = Recipe(extend=_extend, shape=_shape)


def build(ref: TaskRef) -> Task:
    return assemble(ref, RECIPE)
