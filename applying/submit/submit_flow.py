"""Submitting a filled form: the click and its result, the unattended decision, and the question you answer with --submit."""

from applying.submit import classify_outcome, click, policy
from applying.park_reasons import Blocked
from applying.run.notify import ping
from applying.sites.carry_on import AGAIN, wants_again
from applying.terminal import warn
from config.apply_settings import SUBMIT_CONFIRM_WAIT_SECONDS
from runtime import control_file
from db.writes import record_application
from documents.naming import job_folder
from views import ui


def click_submit(page, job: dict, url: str, ats: str):
    """Click Submit and say what the page did. Returns (status, outcome): status is "applied" (confirmed) or
    "submitted-unverified", or None for a problem (bot check, code, rejected). Raises Blocked when nothing was clicked."""
    outcome, files = click.submit(page, job, url, ats, job_folder(job), SUBMIT_CONFIRM_WAIT_SECONDS)
    if files:
        ui.note(f"What the page showed after Submit is saved: {files[0].parent}")
    if outcome.status == classify_outcome.CONFIRMED:
        ui.decision("ok", f"submitted: {outcome.detail}")
        return "applied", outcome
    if outcome.status == classify_outcome.UNVERIFIED:
        ui.decision("warn", f"clicked Submit, but not confirmed: {outcome.detail}")
        return "submitted-unverified", outcome
    ui.decision("bad", f"{outcome.reason}: {outcome.detail}")   # a problem: attended, you may be able to finish it
    return None, outcome


def auto_submit(page, job: dict, url: str, ats: str, verdict, form_found: bool) -> str:
    """--full-auto with SUBMIT_MODE = "safe-sites" or "all-sites", after a job was filled with nothing left for you. Returns filled | held |
    applied | submitted-unverified. Raises Blocked when the click did not happen or the site refused the application."""
    if not verdict.submit:
        record_application(job["job_url"], "held", apply_url=url, ats=ats, note="; ".join(verdict.reasons)[:200])
        ui.note("Held, not submitted. Review it with  python apply.py --url <job link> --submit")
        return "held"
    if not form_found:
        warn(f"The {ats} form is not at its last step: it stays filled for you.")
        return "filled"
    if not control_file.checkpoint("before Submit"):   # a stop or pause is honoured before the click, never after it
        ui.note("Stopped before Submit. The job stays filled.")
        return "filled"
    status, outcome = click_submit(page, job, url, ats)
    if status is None:
        raise Blocked(outcome.reason, outcome.detail)
    record_application(job["job_url"], status, apply_url=url, ats=ats, note=outcome.detail[:200])
    policy.count_submitted(status)
    return status


def ask_submit(page, job: dict, url: str, ats: str, report_pages: list, ask) -> str:
    """--submit: you reviewed the form; y clicks Submit, n leaves it open, s skips the job for good.
    Returns applied | submitted-unverified | skipped | opened, or "again" for r (fill again from this page). Raises Blocked when the click did not happen or the site refused."""
    open_items = sum(len(r.attention) for r in report_pages)
    if open_items:
        warn(f"{open_items} field(s) above still need you. Fix them in the browser before you answer y.")
    ping()   # a question is waiting for you
    reply = ask("\n  Review the form and fix anything in the browser.\n"
                "  Submit this application?  y = click Submit,  n = not yet,  s = skip this job for good,\n"
                "  r = it isn't finished: keep filling from this page: ").strip().lower()
    if wants_again(reply):
        return AGAIN
    if reply.startswith("s"):
        return "skipped"
    if not reply.startswith("y"):
        return "opened"
    status, outcome = click_submit(page, job, url, ats)
    if status:
        return status
    ping()   # a question is waiting for you
    reply = ask("  Finish it in the browser if you can.  a = it went through,  Enter = it did not: ").strip().lower()
    if reply.startswith("a"):
        return "applied"
    raise Blocked(outcome.reason, outcome.detail)
