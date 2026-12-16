"""Clicks Submit for you, on a Greenhouse, Lever or Ashby form that is already filled in.

Only apply.py --url <job> --submit gets here, and only after you answered y. It is the one place the tool presses a
Submit button, so it is strict:

  - it finds the button by its visible words ("Submit", "Submit application") and clicks nothing else;
  - no button, or more than one, means it clicks nothing and the job is parked ("Submit button not found");
  - the job is recorded as "submitting" BEFORE the click, so a crash can never leave it looking untouched;
  - what happened is read from the page afterwards (applying/confirmation.py). "applied" is recorded only when the
    page really says the application was received; otherwise "submitted-unverified" (check it) or parked.
"""

import re
from pathlib import Path

from applying import confirmation
from applying.blocked import Blocked, SUBMIT_NO_BUTTON
from runtime import run_log
from db.writes import record_application

# The words of a final Submit button. Anchored on both sides, so "Submit a referral" or "Resubmit" never match.
SUBMIT_WORDS = re.compile(r"^\s*submit(\s+(my|your|the))?(\s+application)?\s*$", re.IGNORECASE)
BUTTONS = "button, input[type=submit], input[type=button], [role=button]"


def _words(element) -> str:
    try:
        text = element.inner_text(timeout=1000) or element.get_attribute("value") or element.get_attribute("aria-label") or ""
    except Exception:
        return ""
    return " ".join(text.split())


def find_submit_button(page):
    """The page's single visible, enabled Submit button. Raises Blocked(SUBMIT_NO_BUTTON) for none or for several."""
    found = []
    for frame in page.frames:
        try:
            candidates = frame.locator(BUTTONS).filter(visible=True)
            count = min(candidates.count(), 60)
        except Exception:
            continue
        for i in range(count):
            element = candidates.nth(i)
            text = _words(element)
            if not SUBMIT_WORDS.match(text):
                continue
            try:
                enabled = element.is_enabled()
            except Exception:
                enabled = False
            found.append((element, text, enabled))
    run_log.log("SUBMIT", "button search", matches=len(found), words=" | ".join(t for _e, t, _on in found) or None)
    if not found:
        raise Blocked(SUBMIT_NO_BUTTON, "no button says Submit")
    if len(found) > 1:
        raise Blocked(SUBMIT_NO_BUTTON, f"{len(found)} buttons say Submit; not guessing which one")
    element, text, enabled = found[0]
    if not enabled:
        raise Blocked(SUBMIT_NO_BUTTON, f'the "{text}" button is disabled (the form is probably not complete)')
    return element, text


def submit(page, job: dict, apply_url: str, ats: str, folder: Path, wait_seconds: float):
    """Click Submit and read the result. Returns (Outcome, files saved as evidence). Raises Blocked when it did not click."""
    button, text = find_submit_button(page)
    if not record_application(job["job_url"], "submitting", apply_url=apply_url, ats=ats):
        raise Blocked(SUBMIT_NO_BUTTON, "the job is not in the database, so nothing was clicked")
    before = confirmation.snapshot(page)
    run_log.log("SUBMIT", "click", job=job["job_url"], ats=ats, button=text, url=page.url)
    try:
        button.click(timeout=5000)
    except Exception as e:   # Playwright gives up before clicking when it cannot click, so nothing was sent
        run_log.log("SUBMIT", "click failed", job=job["job_url"], error=type(e).__name__)
        raise Blocked(SUBMIT_NO_BUTTON, f"the click did not go through ({type(e).__name__})")
    outcome, now = confirmation.await_outcome(page, before, wait_seconds)
    files = confirmation.save_evidence(folder, page, now, outcome)
    return outcome, files
