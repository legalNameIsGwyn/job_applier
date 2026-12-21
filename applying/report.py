"""Saves what the tool filled in for each job, so you can check it later.

One text file per job, `fill_report.txt` in the job's application folder (next to the resume and cover letter).
Each run adds a dated section at the bottom; nothing is overwritten. It holds the exact values typed into the
form (name, phone, self-identification answers...), so it stays in the private, git-ignored applications folder.

Report is what one filled page hands back; the fillers fill it in and the terminal prints it.
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from views import ui


BOX_LEFT = "required checkbox, left for you"
DRAFTED = "drafted by the model: read it before sending"
REVIEW = "review: "   # how a remark of the answer review starts


def is_doubt(why: str) -> bool:
    """Something to look at before sending, not something missing from the form."""
    return why == DRAFTED or why.startswith(REVIEW)


@dataclass
class Report:
    filled: list = field(default_factory=list)       # (label, shown value, source)
    attention: list = field(default_factory=list)    # (label, why)
    uploaded: list = field(default_factory=list)     # file names
    documents: list = field(default_factory=list)    # where those files are (Path), and the cover letter that was typed into a box
    entries: list = field(default_factory=list)      # what was typed or chosen, in full, for applying/answers/review.py
    blanks: list = field(default_factory=list)       # required fields left blank (label, kind, options, the scanned field)
    doubts: list = field(default_factory=list)       # (label, why): remarks of the answer review, and drafts when you approve the form yourself. They don't stop the form
    questions: list = field(default_factory=list)    # required questions nothing could answer (label, kind, options): the job parks
    again: bool = False                              # you answered its questions, and the same page was filled once more

    def settle(self) -> None:
        """The page is filled again: what it still needs is in the next report. What the model wrote stays marked here."""
        self.again = True
        self.questions.clear()
        self.blanks.clear()
        self.attention[:] = [a for a in self.attention if is_doubt(a[1])]


def open_questions(pages: list) -> list[dict]:
    """Everything on the filled pages that needs you, saved with a parked job:
      {"label", "kind", "options"}            a question nothing could answer
      {"label", "kind", "options", "draft"}   an answer the model wrote, in full, for you to read
      {"label", "kind": "checkbox", "why"}    a required box that is only ticked when you say so
      {"label", "kind": "note", "why"}        anything else (a file, a field that couldn't be filled)"""
    found = []
    for report in pages:
        mine = [dict(q) for q in report.questions]
        needed = {label for label, _why in report.attention}
        mine += [dict(label=e["label"], kind=e["kind"], options=e["options"], draft=e["value"])
                 for e in report.entries if e["source"] == "draft" and e["label"] in needed]
        covered = {q["label"] for q in mine}
        found += mine + [dict(label=label, kind="checkbox" if why == BOX_LEFT else "note", why=why) for label, why in report.attention if label not in covered]
    return found


def set_doubts_aside(report: Report) -> None:
    """You will see the whole form before it is sent: drafts and remarks are shown there instead of stopping it."""
    report.doubts[:0] = [a for a in report.attention if is_doubt(a[1])]   # first: a draft matters more than a remark
    report.attention[:] = [a for a in report.attention if not is_doubt(a[1])]


def set_fixed_aside(report: Report) -> None:
    """You said you fixed what the form still needed: it is shown again before you approve, but no longer stops the form."""
    report.doubts += [(label, f"{why} (you said it is done: check it in the picture)") for label, why in report.attention]
    report.attention[:] = []


REPORT_NAME = "fill_report.txt"
RESULTS = {
    "applied": "you said you submitted it",
    "skipped": "you skipped this job",
    "opened": "left open, not submitted yet",
    "filled": "filled by --full-auto, not submitted",
    "closed": "posting closed",
    "parked": "parked: it needed you",
    "held": "held: filled, but the submit policy said not to submit it",
    "submitting": "the Submit button was about to be clicked (check the result)",
    "submitted-unverified": "submitted, but no confirmation page was recognised: check it",
    "error": "stopped by an error",
}


def render_section(job: dict, url: str, ats: str, pages: list, result: str, when: datetime | None = None,
                   verdict=None) -> str:
    """The text of one run: header, then each filled page's fields and the fields that needed you."""
    when = when or datetime.now()
    lines = [f"=== {when:%Y-%m-%d %H:%M}   {job.get('title', '')} - {job.get('company', '')}   [{ats}] ===",
             f"Link:   {url}",
             f"Result: {RESULTS.get(result, result)}"]
    if verdict is not None:   # --full-auto with AUTO_SUBMIT on or dry-run (applying/submit/policy.py)
        lines.append(f"Submit: {verdict.line()}")
    if not pages:
        lines.append("Nothing was filled (no form was found or the run stopped before one).")
    for number, report in enumerate(pages, start=1):
        lines.append(f"\nPage {number}")
        if report.uploaded:
            lines.append(f"  Uploaded: {', '.join(report.uploaded)}")
        drafts = {e["label"]: e["value"] for e in report.entries if e["source"] == "draft"}   # in full: you want to read these
        for label, value, source in report.filled:
            value = drafts.get(label, value) if source == "draft" else value
            lines.append(f"  [{source:>7}] {label[:80]}: {value}")
        if report.attention:
            lines.append("  NEEDS YOUR ATTENTION:")
            for label, why in report.attention:
                lines.append(f"    - {label[:80]}: {why}")
        if report.doubts:
            lines.append("  REMARKS (they don't stop the form):")
            for label, why in report.doubts:
                lines.append(f"    - {label[:80]}: {why}")
    return "\n".join(lines) + "\n"


def save_fill_report(folder: Path, job: dict, url: str, ats: str, pages: list, result: str, verdict=None) -> Path | None:
    """Append this run to the job's fill_report.txt. Returns the file, or None if it couldn't be written."""
    path = Path(folder) / REPORT_NAME
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        section = render_section(job, url, ats, pages, result, verdict=verdict)
        existing = path.read_text(encoding="utf-8").rstrip("\n") if path.exists() else ""
        path.write_text((existing + "\n\n" if existing else "") + section, encoding="utf-8")
        return path
    except OSError as e:
        ui.show(f"  (could not save the fill report: {e})")
        return None
