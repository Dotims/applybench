"""The candidate's resume as plain text and as a PDF."""

from __future__ import annotations

import hashlib
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer

from applybench.tasks.model import Candidate

_FONTS = Path(__file__).parent / "fonts"


def resume_filename(candidate: Candidate) -> str:
    return f"{candidate.given_name}_{candidate.family_name}_CV.pdf"


def _blocks(candidate: Candidate) -> list[tuple[str, str]]:
    resume = candidate.resume
    contact = f"{candidate.email} | {candidate.phone} | {candidate.city}, {candidate.country}"
    blocks = [
        ("name", candidate.full_name),
        ("body", contact),
        ("body", f"{candidate.profile_url} | {candidate.website_url}"),
        ("heading", "Summary"),
        ("body", resume.summary),
        ("heading", "Experience"),
    ]
    for job in resume.jobs:
        blocks.append(("strong", f"{job.title}, {job.employer} ({job.city})"))
        blocks.append(("body", f"{job.start} to {job.end}"))
        blocks.extend(("body", f"- {line}") for line in job.lines)
    blocks.append(("heading", "Education"))
    for school in resume.schools:
        blocks.append(("strong", f"{school.degree} {school.field}, {school.name}"))
        blocks.append(("body", f"{school.start_year} to {school.end_year}"))
    blocks.append(("heading", "Skills"))
    blocks.append(("body", ", ".join(resume.skills)))
    blocks.append(("heading", "Languages"))
    blocks.append(("body", ", ".join(f"{name} ({level})" for name, level in candidate.languages)))
    return blocks


def resume_text(candidate: Candidate) -> str:
    lines: list[str] = []
    for style, text in _blocks(candidate):
        if style == "heading":
            lines.extend(("", text.upper()))
        else:
            lines.append(text)
    return "\n".join(lines)


@lru_cache(maxsize=1)
def _styles() -> dict[str, ParagraphStyle]:
    pdfmetrics.registerFont(TTFont("Body", str(_FONTS / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("Body-Bold", str(_FONTS / "DejaVuSans-Bold.ttf")))
    return {
        "name": ParagraphStyle("name", fontName="Body-Bold", fontSize=18, leading=24),
        "heading": ParagraphStyle(
            "heading", fontName="Body-Bold", fontSize=11, leading=16, spaceBefore=10
        ),
        "strong": ParagraphStyle(
            "strong", fontName="Body-Bold", fontSize=9.5, leading=14, spaceBefore=4
        ),
        "body": ParagraphStyle("body", fontName="Body", fontSize=9.5, leading=14),
    }


def resume_pdf(candidate: Candidate) -> bytes:
    styles = _styles()
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"{candidate.full_name} - CV",
        author=candidate.full_name,
        invariant=1,
    )
    story: list[Flowable] = []
    for style, text in _blocks(candidate):
        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        story.append(Paragraph(safe, styles[style]))
        if style == "name":
            story.append(Spacer(1, 2 * mm))
    document.build(story)
    return buffer.getvalue()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
