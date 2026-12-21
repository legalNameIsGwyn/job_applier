"""Adds a work history block to the form for each job in resume.json, with the form's own "Add Work Experience" button."""

import re

from applying.answers.work_history import blocks_missing
from applying.sites.redrawn_form import scan
from applying.sites.steps import body_text
from runtime import run_log

ADD = re.compile(r"^\W*add (another |a |an |new |more |additional )*((work|job|employment|previous) )?(experience|history|employer|employment|job|position)\W*$", re.I)
ENTRY_NEEDED = re.compile(r"enter at least (\d+|one) entr", re.I)
WAIT_MS = 8000
MOST = 8


def _count(fields: list[dict]) -> int:
    return len({f["job"]["index"] for f in fields if f.get("section") == "work"})


def _add_button(frame):
    """The one button that adds a job, or None. A link to another page is never clicked."""
    found = frame.locator("a, button, [role=button], input[type=button]").filter(visible=True)
    names = found.evaluate_all("els => els.map(e => [(e.innerText || e.value || '').replace(/\\s+/g, ' ').trim(), e.tagName === 'A' ? e.getAttribute('href') || '' : ''])")
    hits = [i for i, (name, link) in enumerate(names) if ADD.match(name) and (not link or link.startswith(("#", "javascript:")))]
    return found.nth(hits[0]) if len(hits) == 1 else None


def add_job_blocks(frame, fields: list[dict], resume: dict) -> list[dict]:
    """The form's fields, with a block for each of your jobs when the form asks for your work history. Never raises."""
    try:
        for _ in range(MOST):
            before = _count(fields)
            asked = any(f["job"]["required"] for f in fields if f.get("section") == "work") if before else bool(ENTRY_NEEDED.search(body_text(frame)))
            button = _add_button(frame) if asked and blocks_missing(resume, fields) else None
            if button is None:
                break
            button.click(timeout=3000)
            waited = 0
            while waited < WAIT_MS:
                frame.wait_for_timeout(400)
                waited += 400
                try:
                    fields = scan(frame)
                except Exception:
                    continue   # the page is loading again
                if _count(fields) > before:
                    break
            run_log.log("FORM", "added a job to the work history", jobs=_count(fields), worked=_count(fields) > before)
            if _count(fields) <= before:
                break
    except Exception as e:
        run_log.log("FORM", "could not add a job to the work history", error=type(e).__name__)
        fields = scan(frame)
    return fields
