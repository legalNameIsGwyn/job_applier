"""How one job is shown while you rate it."""

import json
import re
import shutil
import textwrap

from config.settings import (
    RATING_CARD_MAX_WIDTH, RATING_CARD_WIDTH, RATING_DESC_CHARS, RATING_DESCRIPTION, RATING_SHOW_MODEL_NOTES,
)
from console.colors import paint
from filtering.years_of_experience import my_years_experience, years_gap_note, years_range
from jobinfo.eligibility import eligibility_flags
from jobinfo.notes import special_notes
from jobinfo.salary import salary_from_text
from jobinfo.summary import posting_summary, summary_points
from rating.duplicate_flow import describe_match

DESC_CHARS = RATING_DESC_CHARS

# Colors for the rating cards: what each kind of text is painted (names and numbers as in console/colors.py)
COLORS = {
    "primary": "blue",     # header, labels
    "accent": "magenta",
    "success": "green",
    "warning": "yellow",
    "danger": "red",
    "cyan": "cyan",
    "gray": "7",           # light gray: body text
}


def colorize(text: str, color: str, bold: bool = False) -> str:
    """Color a piece of a rating card; color is a key of COLORS."""
    return paint(text, COLORS[color], bold)


def success_text(text: str) -> str:
    return colorize(text, "success")


def warning_text(text: str) -> str:
    return colorize(text, "warning")


def danger_text(text: str, bold: bool = False) -> str:
    return colorize(text, "danger", bold)


def cyan_text(text: str) -> str:
    return colorize(text, "cyan")


def gray_text(text: str) -> str:
    return colorize(text, "gray")


def primary_text(text: str, bold: bool = False) -> str:
    return colorize(text, "primary", bold)


def _json_list(value) -> list[str]:
    try:
        items = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    return [str(i) for i in items] if isinstance(items, list) else []


BULLET = "•"
SEP = "\u00a0· "                                          # the dot stays with the skill before it
LABEL_W = 10                                              # width of the label column
CARD_SECTIONS = ("Responsibilities", "Requirements", "Nice to have")   # delete a name to hide that section
CARD_MAX_BULLETS = None                                   # None = show every bullet


def _width() -> int:
    """Card width: RATING_CARD_WIDTH if set, otherwise the terminal's width (capped at RATING_CARD_MAX_WIDTH)."""
    if RATING_CARD_WIDTH:
        return max(40, int(RATING_CARD_WIDTH))
    columns = shutil.get_terminal_size((100, 24)).columns
    return max(60, min(columns - 2, RATING_CARD_MAX_WIDTH))


def _wrap_lines(text: str, width: int, first: str = "", rest: str = "") -> list[str]:
    """Wrap to width; a non-breaking space inside a phrase keeps it on one line."""
    lines = textwrap.wrap(text, max(width, 20), initial_indent=first, subsequent_indent=rest,
                          break_on_hyphens=False)
    return [line.replace("\u00a0", " ") for line in lines] or [first.rstrip()]


def _field(label: str, lines: list[str], paint, show) -> None:
    """Print lines beside a label; later lines line up under the first."""
    for n, line in enumerate(lines):
        head = primary_text(label.ljust(LABEL_W)) if n == 0 else " " * LABEL_W
        show(f" {head} {paint(line)}")


def _text_field(label: str, text: str, paint, show) -> None:
    _field(label, _wrap_lines(text, _width() - LABEL_W - 2), paint, show)


def _bullet_field(label: str, items: list[str], paint, show) -> None:
    lines = []
    for item in items:
        lines += _wrap_lines(item, _width() - LABEL_W - 2, f"{BULLET} ", "  ")
    _field(label, lines, paint, show)


def _pretty_salary(text: str) -> str:
    text = re.sub(r"(\d)\.00\b", r"\1", text or "")
    text = re.sub(r"\s+(?:-|—)\s+", " – ", text)
    return " ".join(text.split())


def _salary_color(text: str):
    """Green for a high yearly salary, red for a low one, gray otherwise (hourly rates are left gray)."""
    match = re.search(r"\d[\d,]*(?:\.\d+)?", text)
    try:
        amount = float(match.group().replace(",", "")) if match else None
    except ValueError:
        amount = None
    if amount is None or amount < 1000 or re.search(r"hour|/hr", text, re.I):
        return gray_text
    return success_text if amount >= 100000 else danger_text if amount < 50000 else gray_text


def _show_salary(job: dict, description: str, show) -> None:
    quoted = _pretty_salary(job.get("salary") or salary_from_text(description))
    _text_field("Salary", quoted or "not listed", _salary_color(quoted) if quoted else gray_text, show)


def _show_years(description: str, show) -> None:
    span = years_range(description)
    if span is None:
        _text_field("Years", "no minimum listed", gray_text, show)
        return
    low, high = span
    asked = f"{low}+ yrs" if high is None else f"{low} yrs" if high == low else f"{low}–{high} yrs"
    mine = my_years_experience()
    if mine >= low:
        _text_field("Years", f"{asked}  (you have {mine:g}: qualified)", success_text, show)
    else:
        _text_field("Years", f"{asked}  (you have {mine:g}: may be underqualified)", danger_text, show)


def _show_model_notes(skills: list[str], gaps: list[str], show) -> None:
    if RATING_SHOW_MODEL_NOTES and skills:
        _text_field("Skills", SEP.join(s.replace(" ", "\u00a0") for s in skills), success_text, show)
    if gaps:
        _bullet_field("Gaps", gaps, danger_text, show)
    elif RATING_SHOW_MODEL_NOTES:
        _text_field("Gaps", "none listed", gray_text, show)


def _show_posting(description: str, show) -> None:
    flat = " ".join(description.split())
    excerpt = flat[:RATING_DESC_CHARS] + (" ..." if len(flat) > RATING_DESC_CHARS else "")
    if RATING_DESCRIPTION == "full":
        _text_field("Posting", flat, gray_text, show)
        return
    if RATING_DESCRIPTION == "excerpt":
        _text_field("Posting", excerpt, gray_text, show)
        return
    summary = posting_summary(description)
    points = summary_points(description, CARD_MAX_BULLETS or 999, 100_000)
    if summary:
        _text_field("Summary", summary, gray_text, show)
    shown = False
    for section in CARD_SECTIONS:
        bullets = [b for b in points.get(section, []) if b[:50] not in summary]   # don't repeat the summary
        if not bullets:
            continue
        if summary or shown:
            show("")
        shown = True
        show(" " + primary_text(section))
        for bullet in bullets:
            for line in _wrap_lines(bullet, _width() - 3, f"{BULLET} ", "  "):
                show("   " + gray_text(line))
    if not summary and not shown:
        _text_field("Posting", excerpt, gray_text, show)


def print_card(i: int, total: int, job: dict, show, similar=()) -> None:
    """One job's card: header, warnings, salary / years / notes, the model's skills and gaps, then the posting."""
    description = job["description"] or ""
    show(cyan_text(f"[{i}/{total}]"))
    show(primary_text("=" * 60))
    show(primary_text(job["title"], bold=True))
    show(gray_text(f"{job['company']}  |  {job['location']}"))
    show(cyan_text(job["job_url"]))
    show(primary_text("=" * 60))
    show("")

    flags = eligibility_flags(job["title"], description)
    for flag in flags:
        show(" " + danger_text(f"!! {flag}", bold=True))
    if flags:
        show("")

    _show_salary(job, description, show)
    _show_years(description, show)
    notes = [n for n in special_notes(job["title"], job["location"], description) if not n.startswith("Asks for")]
    if notes:
        _bullet_field("Notes", notes, warning_text, show)
    if similar:
        _bullet_field("Similar", [f"Possibly the same posting: {describe_match(s, o)}" for s, o in similar], danger_text, show)
    show("")

    gaps = _json_list(job.get("gaps"))
    gap_note = years_gap_note(description)
    if gap_note:
        gaps = [gap_note] + gaps
    _show_model_notes(_json_list(job.get("matched_skills")), gaps, show)
    show("")

    _show_posting(description, show)
    show("")


def show_full(job: dict, show) -> None:
    show("")
    show(primary_text("-" * 60))
    for line in textwrap.wrap(" ".join((job["description"] or "").split()), _width()):
        show(gray_text(line))
    show(primary_text("-" * 60))
