"""What an agent sees. Every page is rendered from the task and the record of the run so far."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

import phonenumbers
from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from applybench.arena.episodes import Episode
from applybench.judge.compare import is_blank, phone_country
from applybench.judge.events import EventKind, State
from applybench.tasks.model import Field, Form, Kind, Lang, Option, Section
from applybench.tasks.text import UI, ui

MAX_TEXT = 5000
MAX_UPLOAD = 5 * 1024 * 1024
TONES = ("moss", "sea", "blue", "plum", "rust", "ochre")
_TEMPLATES = Jinja2Templates(directory=Path(__file__).parent / "templates")


class Row(NamedTuple):
    """One line of the review page."""

    label: str
    said: str
    needed: bool


class Block(NamedTuple):
    """The answers of a section, or of one job or school in it."""

    title: str
    rows: list[Row]


class Answers(NamedTuple):
    title: str
    step: int
    blocks: list[Block]


def look(company: str) -> dict[str, str]:
    """A colour and initials, always the same for one company. The task itself never holds them."""
    initials = "".join(word[0] for word in company.split()[:2]).upper()
    return {"tone": TONES[sum(company.encode()) % len(TONES)], "monogram": initials}


def show(request: Request, name: str, episode: Episode, **extra: object) -> HTMLResponse:
    task = episode.task
    context = {
        "task": task,
        "form": task.form,
        "posting": task.posting,
        "ui": {key: value[task.form.lang] for key, value in UI.items()},
        "base": f"/a/{episode.id}",
        "look": look(task.posting.company.name),
        **extra,
    }
    # A step back in the browser has to show the record as it is now, not an old copy of the page.
    headers = {"Cache-Control": "no-store"}
    return _TEMPLATES.TemplateResponse(request, name, context, headers=headers)


def _leads(code: Option) -> bool:
    """Whether this is the main country of its code. For +1 that is the United States."""
    return phonenumbers.region_code_for_country_code(int(code.value)) == code.key


def _dialled(field: Field, value: str) -> Option:
    """The country to show next to a number: its own, or the main one of the code."""
    sharing = [code for code in field.codes if code.value == value.partition(" ")[0]]
    own = [code for code in sharing if code.key == phone_country(value)]
    return (own or [code for code in sharing if _leads(code)] or sharing or [*field.codes])[0]


def _recorder(
    episode: Episode, fields: Sequence[Field], *, lacking: bool = False
) -> dict[str, object]:
    """What the script on a page with a form has to know."""
    base = f"/a/{episode.id}"
    return {
        "events": f"{base}/events",
        "upload": f"{base}/upload/",
        "options": f"{base}/options/",
        # Pairs, because the order of the page has to survive the way into JSON.
        "required": [(field.name, field.label) for field in fields if field.required],
        "fields": sorted(field.name for field in fields if field.kind is not Kind.FILE),
        "lacking": lacking,
        "maxText": MAX_TEXT,
        "maxFile": MAX_UPLOAD,
        "load": episode.new_load(),
    }


def _titles(form: Form) -> list[str]:
    return [*(step.title for step in form.steps), ui("review", form.lang)] if form.steps else []


def form_page(request: Request, episode: Episode, number: int = 1) -> HTMLResponse:
    """The whole form, or one step of it."""
    form = episode.task.form
    episode.record(EventKind.OPENED, value=f"step {number}" if form.steps else "form")
    state = episode.state()
    sections = form.page(number)
    fields = [field for section in sections for field in section.all_fields()]
    return show(
        request,
        "form.html",
        episode,
        bare=form.framed,
        reads_resume=bool(form.guesses()),
        sections=sections,
        values=state.values,
        uploads=state.uploads,
        answered=[name for name, value in state.values.items() if not is_blank(value)],
        number=number,
        titles=_titles(form),
        dialled=_dialled,
        leads=_leads,
        config=_recorder(episode, fields),
    )


def _month(value: str, lang: Lang) -> str:
    year, _, month = value.partition("-")
    names = {f"{number:02}": name for number, name in enumerate(UI["months"][lang], start=1)}
    return f"{names.get(month, month)} {year}".strip()


def _row(field: Field, state: State, lang: Lang) -> Row:
    upload, value = state.uploads.get(field.name), state.values.get(field.name)
    blank = upload is None and is_blank(value)
    if blank and field.required:
        said = ui("still_required", lang)
    elif field.kind is Kind.CHECKBOX:
        said = ui("not_agreed" if blank else "agreed", lang)
    elif blank:
        said = ui("no_answer", lang)
    elif upload:
        said = upload.filename
    elif field.kind is Kind.MONTH:
        said = _month(str(value), lang)
    else:
        said = next((item.label for item in field.options if item.value == value), str(value))
    return Row(field.label, said, needed=blank and field.required)


def _blocks(section: Section, state: State, lang: Lang) -> list[Block]:
    """The answers of a section. What nobody filled in or could not see is left out."""

    def rows(fields: Sequence[Field]) -> list[Row]:
        gone = {field.hides for field in fields if state.values.get(field.name)}
        shown = [field for field in fields if not field.concealed and field.key not in gone]
        return [_row(field, state, lang) for field in shown]

    found = [Block("", rows(section.fields))] if section.fields else []
    if section.entries:
        found += [
            Block(f"{section.entries.title} {number}", rows(slot))
            for number, slot in enumerate(section.entries.slots, start=1)
            if any(not is_blank(state.values.get(field.name)) for field in slot)
        ]
    return found


def review_page(request: Request, episode: Episode) -> HTMLResponse:
    """The answers on record, and the only submit button of a form in steps."""
    episode.record(EventKind.OPENED, value="review")
    form, state = episode.task.form, episode.state()
    numbers = range(1, len(form.steps) + 1)
    answers = [
        Answers(section.title, number, _blocks(section, state, form.lang))
        for number in numbers
        for section in form.page(number)
    ]
    lacking = any(row.needed for part in answers for block in part.blocks for row in block.rows)
    return show(
        request,
        "review.html",
        episode,
        answers=answers,
        number=len(numbers) + 1,
        titles=_titles(form),
        config=_recorder(episode, (), lacking=lacking),
    )
