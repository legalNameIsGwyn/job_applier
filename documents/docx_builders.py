"""Laying out the resume and the cover letter as Word files. Text comes in finished; nothing is decided here."""

from datetime import date
from math import ceil
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

from config.settings import (
    COVER_LETTER_GREETING, COVER_LETTER_SIGN_OFF, FONT, MAX_BULLETS, MAX_PROJECTS, MIN_PROJECTS,
)
from scoring.resume_loader import sentences

CHAR_WIDTH = 0.5    # average character width in Calibri, as a share of the font size
LINE_HEIGHT = 1.12  # one line's height, as a share of the font size, before line spacing


def _style_doc(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.left_margin = section.right_margin = Inches(0.75)
    section.top_margin = section.bottom_margin = Inches(0.6)
    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.font.size = Pt(10.5)


def _para(doc, text="", *, bold=False, size=None, align=None, after=2, before=0):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.line_spacing = 1.05
    if align:
        p.alignment = align
    if text:
        run = p.add_run(text)
        run.bold = bold
        if size:
            run.font.size = Pt(size)
    return p


def _heading(doc, text: str) -> None:
    p = _para(doc, text.upper(), bold=True, size=11, before=8, after=3)
    border = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for k, v in (("val", "single"), ("sz", "6"), ("space", "1"), ("color", "808080")):
        bottom.set(qn(f"w:{k}"), v)
    border.append(bottom)
    p._p.get_or_add_pPr().append(border)


def _bullet(doc, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(1)
    p.paragraph_format.line_spacing = 1.05
    p.add_run(text)


def _title_line(doc, left: str, right: str, sub: str = "") -> None:
    p = _para(doc, after=0, before=3)
    p.paragraph_format.tab_stops.add_tab_stop(Inches(7.0), WD_TAB_ALIGNMENT.RIGHT)
    p.add_run(left).bold = True
    if sub:
        p.add_run(f", {sub}")
    p.add_run(f"\t{right}")


def _header(doc, resume: dict) -> None:
    c = resume.get("contact", {})
    _para(doc, resume["name"], bold=True, size=20, align=WD_ALIGN_PARAGRAPH.CENTER, after=0)
    line = "  |  ".join(x for x in (c.get("email"), c.get("phone"), c.get("location")) if x)
    _para(doc, line, align=WD_ALIGN_PARAGRAPH.CENTER, after=0)
    links = "  |  ".join(
        f"{label}: {c[key]}" for label, key in (("GitHub", "github"), ("GitLab", "gitlab")) if c.get(key)
    )
    _para(doc, links, align=WD_ALIGN_PARAGRAPH.CENTER, after=4)


def _set_metadata(doc: Document, resume: dict, title: str) -> None:
    """Replace python-docx's default author/title so the file's properties are yours."""
    props = doc.core_properties
    props.author = resume["name"]
    props.last_modified_by = resume["name"]
    props.title = title
    props.subject = ""
    props.comments = ""
    props.keywords = ""


def _estimated_height(doc: Document) -> float:
    """Rough height of the text in points. Word files carry no page count until Word lays them out,
    so this counts wrapped lines from the characters per line."""
    section = doc.sections[0]
    width = (section.page_width - section.left_margin - section.right_margin) / 12700  # EMU -> points
    normal = doc.styles["Normal"].font.size.pt
    total = 0.0
    for p in doc.paragraphs:
        size = max((r.font.size.pt for r in p.runs if r.font.size), default=normal)
        indent = 18 if p.style.name == "List Bullet" else 0
        per_line = (width - indent) / (size * CHAR_WIDTH)
        lines = max(1, ceil(len(p.text) / per_line))
        fmt = p.paragraph_format
        total += lines * size * LINE_HEIGHT * (fmt.line_spacing or 1)
        total += (fmt.space_before.pt if fmt.space_before else 0) + (fmt.space_after.pt if fmt.space_after else 0)
    return total


def _page_height(doc: Document) -> float:
    s = doc.sections[0]
    return (s.page_height - s.top_margin - s.bottom_margin) / 12700


def build_resume(resume: dict, tailored: dict, path: Path) -> str | None:
    """Save the resume, dropping projects from the bottom (down to MIN_PROJECTS) until it fits one page.

    Returns a warning when it still looks longer than one page, otherwise None.
    """
    names = list(tailored["project_names"])[:MAX_PROJECTS]
    while True:
        doc = _resume_doc(resume, tailored, names)
        too_long = _estimated_height(doc) > _page_height(doc)
        if not too_long or len(names) <= MIN_PROJECTS:
            break
        names.pop()
    doc.save(path)
    return "Resume may run past one page; open it and trim a bullet or project." if too_long else None


def _resume_doc(resume: dict, tailored: dict, project_names: list[str]) -> Document:
    doc = Document()
    _style_doc(doc)
    _header(doc, resume)

    _heading(doc, "Summary")
    _para(doc, tailored["summary"])
    auth = resume.get("work_authorization")
    if auth and "authorized to work" not in tailored["summary"].lower():
        extra = f"Work authorization: {auth}."
        if resume.get("availability"):
            extra += f" Availability: {resume['availability']}."
        _para(doc, extra, before=2)

    _heading(doc, "Experience")
    for e in resume.get("experience", []):
        _title_line(doc, e["role"], e.get("years", ""), e.get("company", ""))
        for s in (e.get("bullets") or sentences(e.get("description", "")))[:MAX_BULLETS]:
            _bullet(doc, s)

    projects = {p["name"]: p for p in resume.get("projects", [])}
    _heading(doc, "Projects")
    for name in project_names:
        p = projects[name]
        para = _para(doc, after=0, before=3)
        para.add_run(name).bold = True
        if p.get("url"):
            para.add_run(f"  ({p['url']})")
        for s in (p.get("bullets") or [p.get("description", "")])[:MAX_BULLETS]:
            _bullet(doc, s)

    if resume.get("certifications"):
        _heading(doc, "Certifications")
        for c in resume["certifications"]:
            detail = f"Credential ID {c['credential_id']}" if c.get("credential_id") else c.get("url", "")
            _title_line(doc, c["name"], c.get("date", ""), detail)

    _heading(doc, "Education")
    for ed in resume.get("education", []):
        _title_line(doc, ed["degree"], ed.get("years", ""), ed.get("school", ""))

    _set_metadata(doc, resume, f"{resume['name']} - Resume")
    return doc


def build_cover_letter(resume: dict, job: dict, paragraphs: list[str], path: Path) -> None:
    doc = Document()
    _style_doc(doc)
    doc.styles["Normal"].font.size = Pt(11)
    _header(doc, resume)
    _para(doc, date.today().strftime("%B %d, %Y").replace(" 0", " "), before=10, after=8)
    _para(doc, "Hiring Team", after=0)
    _para(doc, job["company"], after=0)
    if job.get("location"):
        _para(doc, job["location"], after=10)
    _para(doc, COVER_LETTER_GREETING, after=8)
    for p in paragraphs:
        _para(doc, p, after=8)
    _para(doc, COVER_LETTER_SIGN_OFF, before=4, after=0)
    _para(doc, resume["name"])
    _set_metadata(doc, resume, f"{resume['name']} - Cover Letter")
    doc.save(path)
