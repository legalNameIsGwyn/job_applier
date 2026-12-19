"""Clicks Submit for you, on an application form that is already filled in.

Two ways lead here: apply.py --url <job> --submit, after you answered y, and --full-auto when SUBMIT_MODE and the submit
policy (applying/submit/policy.py) allow it. It is the one place the tool presses a
Submit button, so it is strict:

  - it finds the button by its visible words ("Submit", "Submit application") and clicks nothing else, except a button
    you picked yourself from pictures in Discord, for this one form;
  - no button, or more than one, means it clicks nothing and the job is parked ("Submit button not found");
  - the job is recorded as "submitting" BEFORE the click, so a crash can never leave it looking untouched;
  - what happened is read from the page afterwards (applying/submit/page_evidence.py). "applied" is recorded only when the
    page really says the application was received; otherwise "submitted-unverified" (check it) or parked.
"""

from pathlib import Path

from applying.park_reasons import Blocked, SUBMIT_NO_BUTTON
from applying.submit import page_evidence
from applying.submit.find_button import find_submit_button
from db.writes import record_application
from runtime import run_log


def submit(page, job: dict, apply_url: str, ats: str, folder: Path, wait_seconds: float):
    """Click Submit and read the result. Returns (Outcome, files saved as evidence). Raises Blocked when it did not click."""
    button, text = find_submit_button(page)
    if not record_application(job["job_url"], "submitting", apply_url=apply_url, ats=ats):
        raise Blocked(SUBMIT_NO_BUTTON, "the job is not in the database, so nothing was clicked")
    before = page_evidence.snapshot(page)
    run_log.log("SUBMIT", "click", job=job["job_url"], ats=ats, button=text, url=page.url)
    try:
        button.click(timeout=5000)
    except Exception as e:   # Playwright gives up before clicking when it cannot click, so nothing was sent
        run_log.log("SUBMIT", "click failed", job=job["job_url"], error=type(e).__name__)
        raise Blocked(SUBMIT_NO_BUTTON, f"the click did not go through ({type(e).__name__})")
    outcome, now = page_evidence.await_outcome(page, before, wait_seconds)
    files = page_evidence.save_evidence(folder, page, now, outcome)
    return outcome, files
