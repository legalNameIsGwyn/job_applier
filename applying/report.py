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


@dataclass
class Report:
    filled: list = field(default_factory=list)       # (label, shown value, source)
    attention: list = field(default_factory=list)    # (label, why)
    uploaded: list = field(default_factory=list)     # file names
    entries: list = field(default_factory=list)      # what was typed or chosen, in full, for applying/answers/review.py
    blanks: list = field(default_factory=list)       # required fields left blank (label, kind, options, the scanned field)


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
        for label, value, source in report.filled:
            lines.append(f"  [{source:>7}] {label[:80]}: {value}")
        if report.attention:
            lines.append("  NEEDS YOUR ATTENTION:")
            for label, why in report.attention:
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
