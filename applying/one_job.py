"""Fill one application from start to finish, then wait for you (or, unattended, decide what it became)."""

from pathlib import Path

import config.apply_settings as _cfg
from applying import question_pictures
from applying.submit import policy
from applying.submit.find_button import find_submit_button
from applying.answers.engine import Answerer
from applying.links.ats_detect import GENERIC_SITES
from runtime.run_mode import full_auto
from applying.park_reasons import Blocked, BOT_CHECK, FIELDS_NEED_YOU, FILLER_STOPPED, NO_FORM, PAGE_CLOSED, stop_for_questions, SentByYou, SUBMIT_NO_BUTTON, SUBMIT_UNCONFIRMED, NoAnswer, can_help, get_help
from runtime.run_mode import parking_enabled
from applying.report import open_questions, save_fill_report, set_fixed_aside
from applying.sites.carry_on import AGAIN, keep_filling, wants_again
from applying.sites.bot_wall import stop_at_wall
from applying.sites.find_form import find_form_frame, open_standard_form
from applying.sites.standard_form import fill_form
from applying.run.notify import ping
from applying.submit.submit_flow import ask_submit, auto_submit, click_submit
from applying.terminal import ask_you, CLOSED_TEXT, print_report, show_line, warn
from config.apply_settings import PAGE_TIMEOUT_MS, WORKDAY_AUTO_ADVANCE, WORKDAY_MAX_STEPS
from config.settings import COVER_LETTER_FILENAME, RESUME_FILENAME
from runtime import run_log
from still_open.check_url import check_open as _check_open
from still_open.closed_text import closed_in_text
from scoring.resume_loader import load_resume
from documents.create import create_application
from documents.naming import job_folder, name_fields, render_name
from views import ui


def check_open(url: str) -> str:
    """still_open.check_url.check_open, with the answer written to the run log."""
    status = _check_open(url)
    run_log.log("CHECK", "still open", url=url, status=status)
    return status


# Optional settings (defaults apply if config/apply_settings.py doesn't have them yet)
GENERIC_AUTO_ADVANCE = getattr(_cfg, "GENERIC_AUTO_ADVANCE", True)
GENERIC_MAX_STEPS = getattr(_cfg, "GENERIC_MAX_STEPS", 10)


def document_files(job: dict) -> tuple[Path, Path]:
    """This job's resume and cover letter paths, creating them first if they don't exist."""
    folder = job_folder(job)
    if not folder.exists():
        ui.tag("DOCS", "Making this job's resume and cover letter first...")
        create_application(job)
    fields = name_fields(load_resume(), job)
    return (folder / f"{render_name(RESUME_FILENAME, fields)}.docx",
            folder / f"{render_name(COVER_LETTER_FILENAME, fields)}.docx")


def unattended_block(outcome: str, pages: list) -> Blocked | None:
    """--full-auto: why this form can't be recorded as filled (it needs you), or None when it can."""
    if outcome == "closed":
        return Blocked(PAGE_CLOSED)
    if outcome != "review":
        return Blocked(FILLER_STOPPED, outcome)
    needs = [label for report in pages for label, _why in report.attention]
    if needs:
        return Blocked(FIELDS_NEED_YOU, "; ".join(" ".join(n.split())[:40] for n in needs)[:120])
    return None


def ask_if_submitted(ask) -> str:
    """The last question of an application: applied | skipped | opened, or "again" to keep filling from this page."""
    ping()   # the form is filled and waiting for you
    reply = ask("\n  Review the form, fix anything, and submit it yourself in the browser.\n"
                "  Then type  a = I submitted it,  s = skip this job for good,  Enter = not yet,\n"
                "  r = it isn't finished: keep filling from this page: ").strip().lower()
    if wants_again(reply):
        return AGAIN
    return "applied" if reply.startswith("a") else "skipped" if reply.startswith("s") else "opened"


def apply_to_job(context, job: dict, url: str, ats: str, ask=ask_you, answerer=None, submit: bool = False,
                 show_report=None, approve=None) -> str:
    """Fill one application and wait for you. Returns applied | skipped | opened | closed | submitted-unverified.
    show_report(report) prints each filled page; None = print_report (a parallel window passes its own).
    With submit=True (--submit, Greenhouse / Lever / Ashby only) it can click Submit for you after you say y.
    approve(page, pages) is asked once the form is complete and has one Submit button (remote/send_one.py): True clicks it,
    anything else leaves it unsent ("opened"). SUBMIT_MODE doesn't matter then: you decide about this one form.
    Raises Blocked when the job needs you and parking is on (applying/park_reasons.py); run() parks it."""
    resume = load_resume()
    resume_file, letter_file = document_files(job)
    answerer = answerer or Answerer(resume, job, ask=ask)

    pages_filled = []                    # every page's Report, saved to the job's fill_report.txt at the end

    def capture(report) -> None:
        pages_filled.append(report)
        (show_report or print_report)(report)

    run_log.log("APPLY", "job start", job=job["job_url"], ats=ats, url=url)

    began = question_pictures.now()
    page = context.new_page()
    result = "error"                     # stays "error" if something raises before you answer
    verdict = None                       # --full-auto: would this filled job be submitted? (applying/submit/policy.py)
    outcome = "review"                   # what the filler reports; only "closed" and the unfinished kinds change it
    form_found = False                   # the form is filled and the page is at its last step, so Submit can be clicked
    def refill() -> str:
        """Go on from the page that is showing, after you fixed something in the browser."""
        return keep_filling(page, ats, answerer, resume_file, letter_file, ask, show_line, capture, {
            "auto_advance": GENERIC_AUTO_ADVANCE, "max_steps": GENERIC_MAX_STEPS,
            "workday_auto_advance": WORKDAY_AUTO_ADVANCE, "workday_max_steps": WORKDAY_MAX_STEPS}, here=False)

    try:
        if ats == "workday":
            import applying.sites.workday as workday
            outcome = workday.run_application(page, url, answerer, resume_file, letter_file, ask=ask, show=show_line,
                                              show_report=capture, auto_advance=WORKDAY_AUTO_ADVANCE,
                                              max_steps=WORKDAY_MAX_STEPS)
            if outcome == "closed":
                warn(CLOSED_TEXT)
            form_found = outcome == "review"   # the wizard stopped on its Review page
        elif ats in GENERIC_SITES:
            import applying.sites.generic_site as generic
            outcome = generic.run_application(page, url, answerer, resume_file, letter_file, ask=ask, show=show_line,
                                              show_report=capture, auto_advance=GENERIC_AUTO_ADVANCE,
                                              max_steps=GENERIC_MAX_STEPS, timeout_ms=PAGE_TIMEOUT_MS)
            if outcome == "closed":
                warn(CLOSED_TEXT)
            form_found = outcome == "review"   # it reached the last page (the Submit button check comes next)
        else:
            frame = open_standard_form(page, url, PAGE_TIMEOUT_MS)
            try:
                body = page.inner_text("body", timeout=5000)
            except Exception:
                body = ""
            closed = closed_in_text(body[:20000]) and frame is None
            if frame is None and not closed:
                wall = stop_at_wall(page, ask)   # a bot check instead of a form: parked as one, not as "form not found"
                if wall == "stop":
                    raise Blocked(BOT_CHECK, "you stopped at the bot check")
                if wall:
                    frame = find_form_frame(page, visible_only=True)
            if closed:
                outcome = "closed"
                warn(CLOSED_TEXT)
            if frame is None and not closed and can_help():
                get_help(NO_FORM)
                outcome = refill()
                form_found = outcome == "review"
            elif frame is None:
                if parking_enabled() and not closed:
                    raise Blocked(NO_FORM)
                warn("Couldn't find the application form on that page. It's open in the browser for you.")
            else:
                if closed_in_text(body[:3000]):
                    warn("The page mentions the job being closed or unavailable. Check before filling in more.")
                form_found = True
                while True:
                    report = fill_form(frame, answerer, resume_file, letter_file)
                    capture(report)
                    if not stop_for_questions(report, answerer):
                        break
        if approve is not None:
            while True:   # once more each time you say: it wasn't sent, fix it
                while True:
                    try:
                        problem = unattended_block(outcome, pages_filled)
                        if problem:
                            raise problem
                        if not form_found:
                            raise Blocked(FILLER_STOPPED, "the form is not at its last page")
                        find_submit_button(page)   # raises Blocked when there is nothing to press: don't ask you for nothing
                        break
                    except Blocked as blocked:
                        if not can_help() or blocked.reason == PAGE_CLOSED:
                            raise
                        if blocked.reason == SUBMIT_NO_BUTTON and hasattr(approve, "pick_button"):
                            if approve.pick_button(page, blocked.detail):   # raises Blocked when you stop
                                continue   # looks once more whether it is still there, then you see the form
                        else:
                            get_help(blocked.reason, blocked.detail)   # raises Blocked when you stop
                        for report in pages_filled:
                            set_fixed_aside(report)
                        if blocked.reason != FIELDS_NEED_YOU:
                            outcome = refill()
                            form_found = outcome == "review"
                result = "opened"
                if approve(page, pages_filled) is not True:
                    break
                result = "error"       # until the page says what happened
                status, seen = click_submit(page, job, url, ats)
                if status == "applied" or (status and not can_help()):
                    result = status
                    break
                if not can_help():
                    raise Blocked(seen.reason, seen.detail)
                try:   # a missing field, a code, a bot check, or no confirmation: you see the page and say how it goes on
                    get_help(seen.reason or SUBMIT_UNCONFIRMED, seen.detail, sent=True)
                except NoAnswer:
                    if status is None:
                        raise
                    result = status    # it may have been sent: never put back on the parked list by itself
                    break
                outcome = refill()     # you said it was not sent: fill what is missing, then you approve it again
                form_found = outcome == "review"
        elif full_auto():   # nobody is here to answer: park what needs you, submit or record the rest, as SUBMIT_MODE says
            problem = unattended_block(outcome, pages_filled)
            if problem:
                raise problem
            result = "filled"
            verdict = policy.judge(job, pages_filled, ats)
            if verdict is not None:
                ui.decision("ok" if verdict.submit else "warn", verdict.line())
            if verdict is not None and policy.submit_mode() == "on":
                result = auto_submit(page, job, url, ats, verdict, form_found)
            else:
                ui.note("Not submitted. Open it with  python apply.py --url <job link>  to check it and submit it yourself.")
        else:
            since = 0                    # the first page filled since you last answered r
            while True:
                if submit and form_found and outcome == "review":
                    answer = ask_submit(page, job, url, ats, pages_filled[since:], ask)
                else:
                    if submit:
                        warn("The program didn't get to the last page, so it can't submit this. It's open in the browser for you.")
                    answer = ask_if_submitted(ask)
                if answer != AGAIN:
                    result = answer
                    break
                since = len(pages_filled)
                try:
                    outcome = keep_filling(page, ats, answerer, resume_file, letter_file, ask, show_line, capture, {
                        "auto_advance": GENERIC_AUTO_ADVANCE, "max_steps": GENERIC_MAX_STEPS,
                        "workday_auto_advance": WORKDAY_AUTO_ADVANCE, "workday_max_steps": WORKDAY_MAX_STEPS})
                except Blocked:
                    raise
                except Exception as e:   # what is filled so far is still in the browser: ask again instead of losing it
                    outcome = "stopped"
                    warn(f"Couldn't keep filling ({type(e).__name__}). The page is still open in the browser.")
                form_found = outcome == "review"
    except SentByYou:
        result = "applied"
        raise
    except Blocked as blocked:
        result = "parked"
        blocked.questions = open_questions(pages_filled)
        raise
    finally:
        question_pictures.after_try(page, job["job_url"], result, began)
        page.close()
        run_log.log("APPLY", "job finished", job=job["job_url"], ats=ats, result=result)
        saved = save_fill_report(job_folder(job), job, url, ats, pages_filled, result, verdict)
        if saved:
            ui.note(f"Fill report saved: {saved}")
    return result
