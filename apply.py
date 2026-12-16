"""Open job applications in a browser and fill them in for you. It NEVER clicks Submit.

    python apply_jobs.py --list                 # which jobs qualify and where they would be filled
    python apply_jobs.py                        # fill the best jobs (APPLY_* settings)
    python apply_jobs.py --top 3                # at most 3 jobs this run
    python apply_jobs.py --min-score 8          # only jobs scoring 8+
    python apply_jobs.py --url <job url>        # one specific job from your database
    python apply_jobs.py --set-url <job url> <employer application url>
                                                # save the employer's own link for a job
    python apply_jobs.py --include-opened       # offer jobs you opened before but didn't finish
    python apply_jobs.py --recheck-links        # forget "no link found" results and search again
    python apply_jobs.py --parked               # open the jobs set aside because they needed you, best score first
    python apply_jobs.py --parked --list        # just show them
    python apply_jobs.py --login                # log in to LinkedIn by hand, once (or --login indeed)
    python apply_jobs.py --profile it_support   # use another profile's scores

LinkedIn jobs: LinkedIn hides the employer's link from logged-out visitors, so each job is searched
for on the company's public Greenhouse / Lever / Ashby job board (AUTO_FIND_LINKS in
config/apply_settings.py) and the result is saved, once per job. --recheck-links searches again.

For each job it opens the application, uploads this job's resume and cover letter (making them
first if needed), fills every field it has an answer for, and then waits. Read the form, fix
anything wrong, press Submit yourself, then tell the terminal what happened.

First time only:   pip install playwright    then    playwright install chromium
Settings: config/apply_settings.py (which jobs, which sites)   config/answers.py (the answers)
"""

import argparse
import re
from collections import Counter
from pathlib import Path

import db.tracking as tracking
from applying.answering import Answerer
from applying.blocked import BOT_CHECK, Blocked, FIELDS_NEED_YOU, FILL_ERROR, FILLER_STOPPED, NO_FORM, PAGE_CLOSED, parking_enabled, set_parking
from applying.notify import notify, ping
from documents.application_maker import create_application, job_folder, name_fields, render_name
from applying.ats import (EASY_APPLY, GENERIC_SITES, IMPLEMENTED, NO_LINK, NO_LINK_MARKERS, RECHECKABLE_MARKERS, application_url, detect_ats,
                 site_key)
from config.apply_settings import (
    APPLY_MAX_PER_RUN, AUTO_FIND_LINKS, BROWSER_PROFILE_DIR, ENABLED_SITES,
    CHECK_STILL_OPEN, FIND_LINKS_MAX, HEADLESS, LINKEDIN_CLICK_APPLY, LINKEDIN_CLICK_ATTEMPTS, LINKEDIN_CLICK_DELAY, LINKEDIN_CLICK_MAX, PAGE_TIMEOUT_MS,
    SLOW_MO_MS, SUBMIT_CONFIRM_WAIT_SECONDS, WORKDAY_AUTO_ADVANCE, WORKDAY_MAX_STEPS,
)
import config.apply_settings as _cfg
from config.settings import COVER_LETTER_FILENAME, DB_PATH, MAX_CONSECUTIVE_FAILURES, RESUME_FILENAME, MIN_SCORE, STALE_AFTER_DAYS
from db.queries import clear_missing_link_markers, get_candidates, parked_jobs   # get_candidates: also imported by tools/summary.py
from db.repo import init_db, record_application, record_parked, set_apply_url
from db.session import active_profile_name, add_profile_arguments, apply_profile_arguments
from core.sheet_sync import auto_sync
from applying.form_filler import fill_form, open_application
from applying import policy
from applying.fill_report import save_fill_report
from applying import confirmation, submitter
from core.filters import filter_reason
from core.job_status import check_open as _check_open, closed_in_text
from core.scorer import MODEL, load_resume
from core.console import INDENT, banner, decision, fmt_score, job_head, note, paint, say, section, step, tag, wrap
from core import budget, control, lock, pacing, runlog
from applying.auto_mode import EXIT_ERROR, EXIT_OK, EXIT_STOPPED, finish, full_auto, log_end, set_full_auto
from core.stop import request_stop, stop_requested
from applying.loop import PassResult, run_loop

def check_open(url: str) -> str:
    """core.job_status.check_open, with the answer written to the run log."""
    status = _check_open(url)
    runlog.log("CHECK", "still open", url=url, status=status)
    return status

# Optional settings (defaults apply if config/apply_settings.py doesn't have them yet)
GENERIC_AUTO_ADVANCE = getattr(_cfg, "GENERIC_AUTO_ADVANCE", True)
GENERIC_MAX_STEPS = getattr(_cfg, "GENERIC_MAX_STEPS", 10)
BROWSER = getattr(_cfg, "BROWSER", "chromium")
PARALLEL_JOBS = getattr(_cfg, "PARALLEL_JOBS", 3)
PARKED_AFTER_RUN = getattr(_cfg, "PARKED_AFTER_RUN", "ask")


# --------------------------------------------------------------------------- choosing jobs
# get_candidates (scored jobs worth applying to that you haven't dealt with yet, best first, for the
# active profile) lives in db/queries.py.


def target_for(job: dict) -> tuple[str | None, str | None, str | None]:
    """(url to open, ATS name, reason it can't be filled or None).

    Uses the employer's own link (apply_url) when there is one; otherwise the job-board link,
    which only works if that link itself is a Greenhouse / Lever / Ashby page.
    """
    marker = job.get("apply_url")
    if marker in NO_LINK_MARKERS:
        site = detect_ats(job["job_url"])
        if marker == EASY_APPLY:
            why = ("LinkedIn Easy Apply: LinkedIn's own form, which isn't supported yet "
                   "(use --set-url if you find the employer's link)")
        elif site == "indeed":
            why = ("Indeed job with no employer link: Indeed's own forms aren't supported yet "
                   "(use --set-url if you find the employer's link)")
        else:
            why = "no employer application link found yet (use --set-url if you have it, or --recheck-links to search again)"
        return job["job_url"], site, why
    link = job.get("apply_url") or job["job_url"]
    ats = detect_ats(link)
    if ats == "linkedin" and not job.get("apply_url"):
        return link, ats, "employer link not looked up yet (raise LINKEDIN_CLICK_MAX, or run again)"
    if ats == "indeed" and not marker:
        return link, ats, "Indeed job: employer link not found (Indeed link-finding isn't built yet; use --set-url)"
    if ats is None:
        return link, None, "not a supported application site (use --set-url to give the employer's link)"
    if ats == "jobboard":
        return link, ats, "that's a job board, not an application page (use --set-url with the employer's link)"
    key = site_key(ats)
    if not ENABLED_SITES.get(key, key == "generic"):   # "generic" is on unless you turn it off
        return link, ats, f"{key} is turned off in config/apply_settings.py"
    if ats not in IMPLEMENTED:
        return link, ats, f"the {ats} filler isn't built yet"
    return application_url(ats, link), ats, None


def document_files(job: dict) -> tuple[Path, Path]:
    """This job's resume and cover letter paths, creating them first if they don't exist."""
    folder = job_folder(job)
    if not folder.exists():
        tag("DOCS", "Making this job's resume and cover letter first...")
        create_application(job)
    fields = name_fields(load_resume(), job)
    return (folder / f"{render_name(RESUME_FILENAME, fields)}.docx",
            folder / f"{render_name(COVER_LETTER_FILENAME, fields)}.docx")


def find_employer_links(jobs: list[dict]) -> int:
    """Find the employer's application link for jobs that don't have one yet.

    LinkedIn hides that link from logged-out visitors, so each job is looked up on the company's
    own public Greenhouse / Lever / Ashby board (same company and title). The result is saved:
    the link if found, or "none" so the job isn't searched for again. Returns how many were searched.
    """
    try:
        from applying.ats_lookup import LinkFinder
    except ImportError:
        tag("APPLY", "ats_lookup.py not found; skipping the company-board search.")
        return 0

    todo = [j for j in jobs if not j.get("apply_url") and "linkedin.com" in j["job_url"]][:FIND_LINKS_MAX]
    if not todo:
        return 0
    tag("APPLY", f"Searching company job boards (Greenhouse, Lever, Ashby) for {len(todo)} job(s)...")
    finder, found = LinkFinder(), 0
    for job in todo:
        link = finder.find(job["company"], job["title"], job.get("location", ""))
        set_apply_url(job["job_url"], link or NO_LINK)
        job["apply_url"] = link or NO_LINK
        found += bool(link)
    tag("APPLY", f"Found a direct application page for {found} of {len(todo)}.")
    return len(todo)


# Chromium keeps a minimized or covered window running at full speed with these (otherwise it may pause timers and
# redraws, and the fillers wait for a page that never finishes).
MINIMIZED_ARGS = ["--start-minimized", "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
                  "--disable-background-timer-throttling"]


def _open_profile(playwright, profile_dir=None):
    """Open the saved browser profile. In a --full-auto run the window starts minimized (BROWSER_MINIMIZED, chromium only)."""
    minimized = bool(getattr(_cfg, "BROWSER_MINIMIZED", True)) and full_auto() and BROWSER == "chromium" and not HEADLESS
    runlog.log("BROWSER", "open", browser=BROWSER, profile=str(profile_dir or BROWSER_PROFILE_DIR), headless=HEADLESS,
               minimized=minimized)
    return getattr(playwright, BROWSER).launch_persistent_context(
        str(profile_dir or BROWSER_PROFILE_DIR), headless=HEADLESS, slow_mo=SLOW_MO_MS, no_viewport=True,
        args=MINIMIZED_ARGS if minimized else [])


def resolve_via_linkedin(jobs: list[dict], parked: list | None = None) -> int:
    """Opt-in: click Apply on LinkedIn (in your logged-in browser) for jobs the board search missed.

    Limits (core/budget.py): LINKEDIN_DAILY_MAX pages a day for every run together, and in --full-auto
    LINKEDIN_OPENS_PER_CYCLE pages per cycle. A login wall or bot check in --full-auto waits a cooldown and tries the
    same posting again; after LINKEDIN_CHECKS_BEFORE_PARK walls on it, that job is parked into `parked`."""
    from applying.linkedin_resolver import resolve_links
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return 0
    # jobs with no link yet (never searched) or that the board search found nothing for
    waiting = [j for j in jobs if (not j.get("apply_url") or j["apply_url"] == NO_LINK)
               and "linkedin.com" in j["job_url"]]
    if not waiting:
        return 0
    allowed = budget.linkedin_allowance()
    if allowed <= 0:
        tag("APPLY", f"Not opening LinkedIn: {budget.linkedin_limit_reason()}. {len(waiting)} posting(s) wait for their employer link.", "warn")
        runlog.log("APPLY", "LinkedIn lookups skipped", waiting=len(waiting), why=budget.linkedin_limit_reason())
        return 0
    todo = waiting[:min(LINKEDIN_CLICK_MAX, allowed)]
    tag("APPLY", f"Opening up to {len(todo)} LinkedIn posting(s) in your logged-in browser to find the employer link "
        f"({len(waiting)} waiting)...")
    with sync_playwright() as p:
        context = _open_profile(p)
        try:
            results = resolve_links(
                context, [j["job_url"] for j in todo], LINKEDIN_CLICK_DELAY, attempts=LINKEDIN_CLICK_ATTEMPTS,
                sleep=lambda seconds: pacing.wait_for(seconds, "between LinkedIn postings"),
                allow_open=lambda: not stop_requested() and budget.take_linkedin_open(),
                cooldown=pacing.cooldown if full_auto() else None,
                max_checks=int(getattr(_cfg, "LINKEDIN_CHECKS_BEFORE_PARK", 3)), pause=pacing.linkedin_pause)
        finally:
            context.close()
    found = closed = retry_later = 0

    for job in todo:
        outcome, url = results.get(job["job_url"], ("login", None))
        if outcome == "link" and url:
            set_apply_url(job["job_url"], url)
            job["apply_url"] = url
            found += 1
        elif outcome == "closed":
            record_application(job["job_url"], "closed", ats="linkedin",
                               note="LinkedIn says it is no longer taking applications")
            jobs.remove(job)   # drop it from this run
            closed += 1
        elif outcome == "easy":    # LinkedIn's own form: final answer, no employer link exists
            set_apply_url(job["job_url"], EASY_APPLY)
            job["apply_url"] = EASY_APPLY
        elif outcome == "blocked":   # the same posting hit a login wall or bot check again and again (--full-auto)
            park_job(job, job["job_url"], "linkedin", Blocked(BOT_CHECK, "LinkedIn showed a login wall or check "
                     f"{getattr(_cfg, 'LINKEDIN_CHECKS_BEFORE_PARK', 3)} times on this posting"),
                     todo.index(job) + 1, len(todo), parked if parked is not None else [])
            jobs.remove(job)
        elif outcome in ("unknown", "error"):   # still failing after every try: left unmarked for the next run
            retry_later += 1
    tag("APPLY", f"Found {found} employer link(s) through LinkedIn."
          + (f" {closed} posting(s) are closed and were dropped." if closed else "")
          + (f" {retry_later} posting(s) didn't work after {LINKEDIN_CLICK_ATTEMPTS} tries and will be tried again next run."
             if retry_later else ""))
    return found


def login(site: str = "linkedin") -> None:
    """Open the saved browser profile on a sign-in page so you can log in by hand, once."""
    from playwright.sync_api import sync_playwright
    url = {"linkedin": "https://www.linkedin.com/login", "indeed": "https://secure.indeed.com/auth"}[site]
    with sync_playwright() as p:
        context = _open_profile(p)
        try:
            page = context.new_page()
            page.goto(url)
            ping()   # waiting for you to sign in
            input(f"Log in to {site} in the browser window (including any verification), then press Enter here: ")
        finally:
            context.close()
    tag("APPLY", "Saved. Your login is remembered in the browser profile folder.")


def forget_missing_links(db_path: str = DB_PATH) -> int:
    """Clear every "none" marker so those jobs are searched for again."""
    return clear_missing_link_markers(RECHECKABLE_MARKERS, db_path)


# ------------------------------------------------------------------------------ console output

# Color of where a filled answer came from; the same words are written to fill_report.txt.
SOURCE_COLORS = {"rule": "green", "learned": "sky", "draft": "orange", "asked": "gold",
                 "blank": "gray", "never": "red", "unknown": "red", "ticked": "mint"}
RESULT_KINDS = {"applied": "ok", "filled": "ok", "skipped": "skip", "closed": "bad", "opened": "warn",
                "held": "warn", "submitting": "warn", "submitted-unverified": "warn"}
CLOSED_TEXT = "The page text says this posting is closed. Not recording it as closed; check it in the browser."


def warn(text: str) -> None:
    tag("APPLY", text, "warn")


def show_line(text: str) -> None:
    """The Workday and generic fillers report progress as plain lines; print them in the console style."""
    body = text.strip()
    if text.startswith("\n"):
        print()
    if not body:
        return

    runlog.log("FILL", "progress", text=body)
    heading = re.match(r"-+\s*(.*?)\s*-+$", body)
    
    if heading:
        print(section(heading.group(1)))
    elif body.lower().startswith("reached"):
        decision("ok", body)
    elif re.search(r"closed|stopping|stopped|couldn.t|can.t find|still on|errors?\b|failed|could not|maximum", body, re.I):
        warn(body)
    else:
        print(wrap(body, color="white"))


def style_prompt(prompt: str) -> str:
    """A question for you, in color: a gold arrow and gold text. The space before the cursor is kept."""
    lead = "\n" * (len(prompt) - len(prompt.lstrip("\n")))
    lines = prompt.strip("\n").split("\n")
    out = []
    for i, line in enumerate(lines):
        space = " " if i == len(lines) - 1 and line.endswith(" ") else ""
        out.append(INDENT + (paint("▶ ", "gold", True) if i == 0 else "  ") + paint(line.strip(), "gold") + space)
    return lead + "\n".join(out)


def ask_you(prompt: str = "") -> str:
    if full_auto():   # nobody to ask: "q" means "stop here" to every question that can still get this far
        runlog.log("ASK", "unattended: answered q", prompt=" ".join(prompt.split()))
        return "q"
    return input(style_prompt(prompt))


def show_result(status: str) -> None:
    decision(RESULT_KINDS.get(status, "skip"), f"{status}: recorded")


def park_job(job: dict, link: str, ats: str, blocked: Blocked, number: int, total: int, parked: list) -> None:
    """Put a job that needs you on the parked list, tell you (a terminal line, no beep), and remember it for this run's summary."""
    try:
        record_parked(job["job_url"], blocked.reason, blocked.detail, apply_url=link, ats=ats)
    except Exception as e:   # a database hiccup must not stop the run; the job is simply offered again next time
        note(f"(couldn't save it to the parked list: {e})")
    parked.append(dict(title=job["title"], company=job["company"], reason=blocked.reason, detail=blocked.detail, job_url=job["job_url"]))
    notify(dict(number=number, total=total, title=job["title"], company=job["company"], state="parked",
                reason=str(blocked), url=link))


def show_parked_summary(parked: list[dict]) -> None:
    """The closing block of a run: what was set aside this run and why, and how many jobs wait on the list in all."""
    if not parked:
        return
    print()
    print(section("PARKED"))
    reasons = Counter(p["reason"] for p in parked)
    tag("APPLY", f"{len(parked)} job(s) parked this run: " + ", ".join(f"{n} {r}" for r, n in reasons.most_common()), "warn")
    for p in parked:
        decision("warn", f"{p['title']} - {p['company']}: {p['reason']}" + (f" ({p['detail'][:80]})" if p["detail"] else ""))
    try:
        waiting = len(parked_jobs())
    except Exception:
        waiting = len(parked)
    note(f"{waiting} job(s) are waiting on the parked list in total.")


def offer_parked(parked: list[dict]) -> None:
    """After a normal run: do the jobs parked in this run now? PARKED_AFTER_RUN = "ask" (y/n), "auto" (no question) or "never"."""
    mode = str(PARKED_AFTER_RUN).strip().lower()
    if not parked or mode == "never" or full_auto():   # unattended: nobody to ask, so the jobs stay parked
        return
    if mode != "auto":   # "ask", and anything unrecognised
        print()
        ping()   # a question is waiting for you
        try:
            reply = ask_you(f"Do the {len(parked)} job(s) parked in this run now? (y/n): ")
        except (KeyboardInterrupt, EOFError):
            reply = ""
        if not reply.strip().lower().startswith("y"):
            note("Okay. Run  python apply_jobs.py --parked  whenever you are ready.")
            return
    run_parked(len(parked), only={p["job_url"] for p in parked})

# ----------------------------------------------------------------------------- one job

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

def click_submit(page, job: dict, url: str, ats: str):
    """Click Submit and say what the page did. Returns (status, outcome): status is "applied" (confirmed) or
    "submitted-unverified", or None for a problem (bot check, code, rejected). Raises Blocked when nothing was clicked."""
    outcome, files = submitter.submit(page, job, url, ats, job_folder(job), SUBMIT_CONFIRM_WAIT_SECONDS)
    if files:
        note(f"What the page showed after Submit is saved: {files[0].parent}")
    if outcome.status == confirmation.CONFIRMED:
        decision("ok", f"submitted: {outcome.detail}")
        return "applied", outcome
    if outcome.status == confirmation.UNVERIFIED:
        decision("warn", f"clicked Submit, but not confirmed: {outcome.detail}")
        return "submitted-unverified", outcome
    decision("bad", f"{outcome.reason}: {outcome.detail}")   # a problem: attended, you may be able to finish it
    return None, outcome


def auto_submit(page, job: dict, url: str, ats: str, verdict, form_found: bool) -> str:
    """--full-auto with SUBMIT_MODE = "safe-sites" or "all-sites", after a job was filled with nothing left for you. Returns filled | held |
    applied | submitted-unverified. Raises Blocked when the click did not happen or the site refused the application."""
    if not verdict.submit:
        record_application(job["job_url"], "held", apply_url=url, ats=ats, note="; ".join(verdict.reasons)[:200])
        note("Held, not submitted. Review it with  python apply_jobs.py --url <job link> --submit")
        return "held"
    if not form_found:
        warn(f"The {ats} form is not at its last step: it stays filled for you.")
        return "filled"
    if not control.checkpoint("before Submit"):   # a stop or pause is honoured before the click, never after it
        note("Stopped before Submit. The job stays filled.")
        return "filled"
    status, outcome = click_submit(page, job, url, ats)
    if status is None:
        raise Blocked(outcome.reason, outcome.detail)
    record_application(job["job_url"], status, apply_url=url, ats=ats, note=outcome.detail[:200])
    policy.count_submitted(status)
    return status


def ask_submit(page, job: dict, url: str, ats: str, report_pages: list, ask) -> str:
    """--submit: you reviewed the form; y clicks Submit, n leaves it open, s skips the job for good.
    Returns applied | submitted-unverified | skipped | opened. Raises Blocked when the click did not happen or the site refused."""
    open_items = sum(len(r.attention) for r in report_pages)
    if open_items:
        warn(f"{open_items} field(s) above still need you. Fix them in the browser before you answer y.")
    ping()   # a question is waiting for you
    reply = ask("\n  Review the form and fix anything in the browser.\n"
                "  Submit this application?  y = click Submit,  n = not yet,  s = skip this job for good: ").strip().lower()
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


def apply_to_job(context, job: dict, url: str, ats: str, ask=ask_you, answerer=None, submit: bool = False) -> str:
    """Fill one application and wait for you. Returns applied | skipped | opened | closed | submitted-unverified.
    With submit=True (--submit, Greenhouse / Lever / Ashby only) it can click Submit for you after you say y.
    Raises Blocked when the job needs you and parking is on (applying/blocked.py); run() parks it."""
    resume = load_resume()
    resume_file, letter_file = document_files(job)
    answerer = answerer or Answerer(resume, job, ask=ask)

    pages_filled = []                    # every page's Report, saved to the job's fill_report.txt at the end

    def capture(report) -> None:
        pages_filled.append(report)
        print_report(report)             # looked up when called, so the parallel worker's replacement still applies

    runlog.log("APPLY", "job start", job=job["job_url"], ats=ats, url=url)

    page = context.new_page()
    result = "error"                     # stays "error" if something raises before you answer
    verdict = None                       # --full-auto: would this filled job be submitted? (applying/policy.py)
    outcome = "review"                   # what the filler reports; only "closed" and the unfinished kinds change it
    form_found = False                   # the form is filled and the page is at its last step, so Submit can be clicked
    try:
        if ats == "workday":
            import applying.workday as workday
            outcome = workday.run_application(page, url, answerer, resume_file, letter_file, ask=ask, show=show_line,
                                              show_report=capture, auto_advance=WORKDAY_AUTO_ADVANCE,
                                              max_steps=WORKDAY_MAX_STEPS)
            if outcome == "closed":
                warn(CLOSED_TEXT)
            form_found = outcome == "review"   # the wizard stopped on its Review page
        elif ats in GENERIC_SITES:
            import applying.generic as generic
            outcome = generic.run_application(page, url, answerer, resume_file, letter_file, ask=ask, show=show_line,
                                              show_report=capture, auto_advance=GENERIC_AUTO_ADVANCE,
                                              max_steps=GENERIC_MAX_STEPS, timeout_ms=PAGE_TIMEOUT_MS)
            if outcome == "closed":
                warn(CLOSED_TEXT)
            form_found = outcome == "review"   # it reached the last page (the Submit button check comes next)
        else:
            frame = open_application(page, url, PAGE_TIMEOUT_MS)
            try:
                body = page.inner_text("body", timeout=5000)
            except Exception:
                body = ""
            closed = closed_in_text(body[:20000]) and frame is None
            if closed:
                outcome = "closed"
                warn(CLOSED_TEXT)
            if frame is None:
                if parking_enabled() and not closed:
                    raise Blocked(NO_FORM)
                warn("Couldn't find the application form on that page. It's open in the browser for you.")
            else:
                if closed_in_text(body[:3000]):
                    warn("The page mentions the job being closed or unavailable. Check before filling in more.")
                form_found = True
                capture(fill_form(frame, answerer, resume_file, letter_file))
        if full_auto():   # nobody is here to answer: park what needs you, record the rest as filled (it is never submitted)
            problem = unattended_block(outcome, pages_filled)
            if problem:
                raise problem
            result = "filled"
            verdict = policy.judge(job, pages_filled, ats)
            if verdict is not None:
                decision("ok" if verdict.submit else "warn", verdict.line())
            if verdict is not None and policy.submit_mode() == "on":
                result = auto_submit(page, job, url, ats, verdict, form_found)
            else:
                note("Not submitted. Open it with  python apply_jobs.py --url <job link>  to check it and submit it yourself.")
        elif submit and form_found and outcome == "review":
            result = ask_submit(page, job, url, ats, pages_filled, ask)
        else:
            if submit:
                warn("No form was found, so there is nothing to submit. It's open in the browser for you.")
            ping()   # the form is filled and waiting for you
            reply = ask("\n  Review the form, fix anything, and submit it yourself in the browser.\n"
                        "  Then type  a = I submitted it,  s = skip this job for good,  Enter = not yet: ")
            reply = reply.strip().lower()
            result = "applied" if reply.startswith("a") else "skipped" if reply.startswith("s") else "opened"
    except Blocked:
        result = "parked"
        raise
    finally:
        page.close()
        runlog.log("APPLY", "job finished", job=job["job_url"], ats=ats, result=result)
        saved = save_fill_report(job_folder(job), job, url, ats, pages_filled, result, verdict)
        if saved:
            note(f"Fill report saved: {saved}")
    return result


def print_report(report) -> None:

    if report.uploaded:
        runlog.log("FILL", "upload", files=", ".join(report.uploaded))
    for label, value, source in report.filled:
        runlog.log("FILL", label, source=source, value=value)
    for label, why in report.attention:
        runlog.log("ATTENTION", label, why=why)

    if report.uploaded:
        say("upload", ", ".join(report.uploaded), color="mint")
    for label, value, source in report.filled:
        text = " ".join(str(value).split())
        text = text if len(text) <= 160 else text[:159] + "…"    # the full text is in fill_report.txt
        first = INDENT + paint(source.ljust(7), SOURCE_COLORS.get(source, "white"), True) + " " \
            + paint(f"{label[:30]:<30}", "gray") + " "
        print(wrap(text, first, INDENT + " " * (7 + 1 + 30 + 1), color="white") if text
              else first + paint("(left blank)", "gray"))
    if report.attention:
        print(section("NEEDS YOUR ATTENTION"))
        for label, why in report.attention:
            decision("warn", f"{label[:60]}: {why}")


# --------------------------------------------------------------------------------- CLI


def drop_filtered(jobs: list[dict]) -> list[dict]:
    """Leave out jobs the current filter rules would skip (title, company, years of experience).
    Nothing is saved: they stay in the database as they are. `python -m tools.check --filters` marks them filtered for good."""
    keep = []
    for job in jobs:
        reason = filter_reason(job["title"], job["company"], job.get("description"))
        if reason:
            decision("skip", f"skip: {job['title']} - {job['company']}: {reason.removeprefix('Filtered: ')}")
        else:
            keep.append(job)
    if len(keep) < len(jobs):
        note(f"{len(jobs) - len(keep)} job(s) skipped by your current filters. "
             "Run  python -m tools.check --filters  to mark them filtered for good.")
    return keep


def run(limit, min_score, days, include_opened=False, url=None, list_only=False, parallel=PARALLEL_JOBS, submit=False) -> PassResult:
    """One apply pass. Returns a PassResult for the --full-auto loop: how many jobs got a status, whether too many
    failed in a row, and whether a stop ended the pass. Attended runs ignore it."""
    init_db()
    policy.reset_tally()
    policy.set_floor(min_score)   # AUTO_SUBMIT_MIN_SCORE = None follows this run's minimum score
    if url and not full_auto():   # you named this job yourself, so you are here: ask instead of parking (this is also how you sign in to an employer's Workday)
        set_parking(False)
    if not list_only:
        auto_sync()   # a status you typed in the sheet is saved before jobs are chosen
    jobs = get_candidates(min_score, days, include_opened, url)
    if not jobs:
        tag("APPLY", "No jobs to apply to (score too low, nothing recent, or all already handled).")
        return PassResult()
    
    if not url:   # --url names a job on purpose, so it is never skipped
        jobs = drop_filtered(jobs)
        if not jobs:
            tag("APPLY", "No jobs left to apply to after your current filters.")
            return PassResult()

    parked = []   # jobs set aside this run
    if AUTO_FIND_LINKS:
        find_employer_links(jobs)
    if LINKEDIN_CLICK_APPLY and not list_only:
        resolve_via_linkedin(jobs, parked)

    ready = []
    handled = len(parked)   # jobs that got a status this pass (a posting parked by the LinkedIn step has one)
    for job in jobs:
        link, ats, reason = target_for(job)
        print()
        job_head(f"{fmt_score(job['match_score'])}  {job['title']}", job["company"], link or job["job_url"])
        status = check_open(link) if (CHECK_STILL_OPEN and not reason) else "open"
        if reason:
            decision("skip", f"skip: {reason}")
        elif status == "closed":
            decision("bad", "closed: the posting is no longer open")
            record_application(job["job_url"], "closed", apply_url=link, ats=ats)
            handled += 1
        else:
            decision("ok", f"ready: {ats}{' (generic filler, best effort)' if ats in GENERIC_SITES else ''}")
            if status == "maybe_closed":
                warn("The page text mentions the job being closed. Not recorded as closed; check it when the form opens.")
            ready.append((job, link, ats))
    print()
    tag("APPLY", f"{len(ready)} of {len(jobs)} job(s) can be filled.")

    if list_only or not ready or limit <= 0:
        show_parked_summary(parked)
        return PassResult(handled=handled)

    if parallel > 1 and len(ready[:limit]) > 1:
        from applying.worker import launch_all
        set_parking(False)   # the separate windows ask you instead of parking
        launch_all(ready[:limit], parallel, prepare=document_files)
        auto_sync()   # what the windows applied to goes into the sheet
        return PassResult(handled=handled)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        tag("APPLY", "Playwright isn't installed. Run:  pip install playwright   then   playwright install chromium")
        if full_auto():
            raise RuntimeError("Playwright isn't installed")   # the loop must not carry on without a browser
        return PassResult(handled=handled)

    done = 0
    failures = 0       # jobs in a row whose filling crashed (--full-auto only)
    trouble = False
    batch = ready[:limit]
    with sync_playwright() as p:
        context = _open_profile(p)
        try:
            for number, (job, link, ats) in enumerate(batch, 1):
                if not control.checkpoint(f"before job {number}/{len(batch)}"):
                    tag("APPLY", "Stopped.")
                    break
                if not url:   # --url names a job on purpose, so the caps never hold it back
                    capped = budget.cap_reason(active_profile_name(), ats)
                    if capped:
                        why, whole_day = capped
                        decision("skip", f"skip: {job['title']} - {job['company']}: {why}")
                        runlog.log("APPLY", "held back by a cap", job=job["job_url"], ats=ats, why=why)
                        if whole_day:
                            tag("APPLY", "Daily cap reached: no more applications today.", "warn")
                            break
                        continue
                if done and not pacing.between_jobs(full_auto()):
                    tag("APPLY", "Stopped.")
                    break

                step(None, "APPLYING", right=f"score {fmt_score(job['match_score'])}")
                print()
                job_head(job["title"], job["company"], link)
                try:
                    status = apply_to_job(context, job, link, ats, submit=submit)
                except KeyboardInterrupt:
                    print()
                    request_stop()
                    tag("APPLY", "Stopped.")
                    break
                except Blocked as b:
                    park_job(job, link, ats, b, number, len(batch), parked)
                    handled += 1
                    failures = 0
                    continue
                except Exception as e:
                    decision("bad", f"failed: {e}")
                    runlog.log("ERROR", "apply failed", job=job["job_url"], ats=ats, message=str(e))
                    if full_auto():   # record it, or the loop would pick this job again and again
                        park_job(job, link, ats, Blocked(FILL_ERROR, " ".join(str(e).split())[:120]), number, len(batch), parked)
                        handled += 1
                        failures += 1
                        if failures >= MAX_CONSECUTIVE_FAILURES:
                            trouble = True
                            tag("APPLY", f"{failures} failures in a row: ending this pass.", "bad")
                            break
                    continue
                record_application(job["job_url"], status, apply_url=link, ats=ats)
                handled += 1
                failures = 0
                if status in ("applied", "filled", "submitted-unverified"):
                    budget.record_apply(active_profile_name(), ats)   # counts toward DAILY_APPLY_CAP and SITE_DAILY_CAPS
                if status == "applied":
                    try:
                        tracking.log_applied(job["job_url"], ats=ats, folder=job_folder(job).name)
                    except Exception as e:   # tracking must never break applying
                        note(f"(couldn't start tracking: {e})")
                done += 1
                show_result(status)
        finally:
            context.close()
    print()
    tag("APPLY", f"Opened {done} application(s).")
    auto_sync()   # what was just applied to goes into the sheet
    show_parked_summary(parked)
    policy.show_summary()   # --full-auto: how many filled jobs would have been submitted

    offer_parked(parked)
    return PassResult(handled=handled, trouble=trouble, stopped=stop_requested())


def scrape_new_jobs() -> int:
    """One scrape-and-score run, the same as python main.py. Returns how many jobs were handled for the first time."""
    import asyncio
    from main import main as scrape_and_score   # imported here: main.py is large and only the loop needs it
    from config.settings import LOCATION, SEARCH_TERMS, SITES
    from db.repo import get_scored_urls
    before = len(get_scored_urls())
    asyncio.run(scrape_and_score(site_names=SITES, search_term=SEARCH_TERMS, location=LOCATION))
    return len(get_scored_urls()) - before


def run_unattended_loop(args) -> bool:
    """--full-auto: apply, scrape, repeat. The rules (backoff, minimum gap, trouble, breaker) are in applying/loop.py.
    Each cycle gets its LinkedIn allowance (budget.start_cycle). False = the circuit breaker ended the run."""
    return run_loop(lambda: run(args.top, args.min_score, args.days, args.include_opened, None, False, 1),
                    scrape_new_jobs, profile=active_profile_name(), cycles=args.cycles, on_cycle=budget.start_cycle)


def refresh_old_parked(jobs: list[dict], min_score: float) -> list[dict]:
    """Start of a --parked run: a job parked longer than STALE_AFTER_DAYS is checked still open, then scored again.
    Closed ones leave the list as 'closed'; ones that now score below min_score leave it as 'skipped'.
    Returns the jobs that stay, best score first."""
    from datetime import timedelta
    from db.models import utcnow
    from db.queries import jobs_for_rescore
    from tools.rescore import rescore

    cutoff = utcnow() - timedelta(days=STALE_AFTER_DAYS)
    old = [j for j in jobs if j.get("parked_at") and j["parked_at"] < cutoff]
    if not old:
        return jobs
    print()
    tag("APPLY", f"{len(old)} parked job(s) are older than {STALE_AFTER_DAYS} days: checking they are still open, then scoring them again.")
    gone, streak = set(), 0
    for job in old:
        name = f"{job['title']} - {job['company']}"
        link, ats, reason = target_for(job)
        if reason:
            continue   # it can't be opened anyway; the open step below says why
        if CHECK_STILL_OPEN and check_open(link) == "closed":
            decision("bad", f"{name}: closed, the posting is no longer open")
            record_application(job["job_url"], "closed", apply_url=link, ats=ats)
            gone.add(job["job_url"])
            continue
        if streak >= MAX_CONSECUTIVE_FAILURES:
            continue   # the model keeps failing, so stop trying this run
        if rescore(url=job["job_url"], assume_yes=True)["failed"]:
            streak += 1
            continue
        streak = 0
        row = next(iter(jobs_for_rescore(url=job["job_url"])), None)
        if row is None or row["match_score"] is None:
            continue   # no description to score from: left as it is
        before, new = job["match_score"], row["match_score"]
        if row["status"] == "filtered" or 0 <= new < min_score:
            record_application(job["job_url"], "skipped", apply_url=link, ats=ats,
                               note=f"rescored {new:g}, below {min_score:g}, after {STALE_AFTER_DAYS}+ days parked")
            decision("skip", f"{name}: score {before:g} -> {new:g}, below {min_score:g}: removed from the parked list")
            gone.add(job["job_url"])
        else:
            job["match_score"] = new
            decision("ok", f"{name}: still open, score {before:g} -> {new:g}")
    return sorted((j for j in jobs if j["job_url"] not in gone), key=lambda j: -j["match_score"])


def run_parked(limit: int, url: str | None = None, list_only: bool = False, only: set | None = None, min_score: float = MIN_SCORE) -> None:
    """apply_jobs.py --parked: the jobs set aside earlier, best score first. You are here, so a blocker asks you
    instead of parking the job again."""
    init_db()
    set_parking(False)
    if not list_only:
        auto_sync()
    jobs = sorted(parked_jobs(url), key=lambda j: -j["match_score"])   # ties stay oldest first

    if only is not None:   # offer_parked: just the jobs parked in the run that just ended
        jobs = [j for j in jobs if j["job_url"] in only]

    if not jobs:
        tag("APPLY", "That job isn't on the parked list." if url else "The parked list is empty.")
        return
    
    if not list_only and limit > 0:
        jobs = refresh_old_parked(jobs, min_score)   # old jobs: still open? still worth it?
        if not jobs:
            tag("APPLY", "No parked jobs left after the check.")
            return
        
    print(section("PARKED"))

    for job in jobs:
        print()
        job_head(f"{fmt_score(job['match_score'])}  {job['title']}", job["company"], job["apply_url"] or job["job_url"])
        why = job["reason"] + (f" ({job['detail'][:80]})" if job["detail"] else "")
        decision("warn", f"{why}; parked {job['tries']} time(s)")
    print()
    tag("APPLY", f"{len(jobs)} job(s) on the parked list.")
    if list_only or limit <= 0:
        return

    ready = []   # the first `limit` jobs that can be opened; closed or unfillable ones don't use up the count
    for job in jobs:
        if len(ready) >= limit:
            break
        name = f"{job['title']} - {job['company']}"
        link, ats, reason = target_for(job)
        if reason:
            decision("skip", f"{name}: skipped, {reason} (it stays parked)")
            continue
        status = check_open(link) if CHECK_STILL_OPEN else "open"
        if status == "closed":
            decision("bad", f"{name}: closed, the posting is no longer open")
            record_application(job["job_url"], "closed", apply_url=link, ats=ats)
            continue
        if status == "maybe_closed":
            warn(f"{name}: the page text mentions the job being closed. Check it when the form opens.")
        ready.append((job, link, ats))
    if not ready:
        tag("APPLY", "Nothing on the parked list can be opened right now.")
        return

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        tag("APPLY", "Playwright isn't installed. Run:  pip install playwright   then   playwright install chromium")
        return

    finished = 0
    with sync_playwright() as p:
        context = _open_profile(p)
        try:
            for number, (job, link, ats) in enumerate(ready, 1):
                if not control.checkpoint(f"before parked job {number}/{len(ready)}"):
                    tag("APPLY", "Stopped. The rest stay on the parked list.")
                    break
                step(None, "APPLYING", right=f"parked {number}/{len(ready)}  score {fmt_score(job['match_score'])}")
                print()
                job_head(job["title"], job["company"], link)
                note(f"It was parked because: {job['reason']}" + (f" ({job['detail'][:80]})" if job["detail"] else ""))
                try:
                    status = apply_to_job(context, job, link, ats)
                except KeyboardInterrupt:
                    print()
                    request_stop()
                    tag("APPLY", "Stopped. The rest stay on the parked list.")
                    break
                except Exception as e:
                    decision("bad", f"failed: {e} (it stays parked)")
                    continue
                if status == "opened":   # you pressed Enter, "not yet"
                    decision("skip", "not yet: it stays on the parked list")
                    continue
                record_application(job["job_url"], status, apply_url=link, ats=ats)
                if status == "applied":
                    try:
                        tracking.log_applied(job["job_url"], ats=ats, folder=job_folder(job).name)
                    except Exception as e:   # tracking must never break applying
                        note(f"(couldn't start tracking: {e})")
                finished += 1
                show_result(status)
        finally:
            context.close()
    print()
    try:
        waiting = len(parked_jobs())
    except Exception:
        waiting = "?"
    tag("APPLY", f"{finished} parked job(s) finished. {waiting} still on the parked list.")
    auto_sync()

def full_auto_conflict(args) -> str | None:
    """Why --full-auto can't be combined with the other flags, or None."""
    if args.login:
        return "--full-auto can't be combined with --login (signing in needs you at the keyboard)."
    if args.parked:
        return "--full-auto can't be combined with --parked (that run asks you questions)."
    if args.parallel > 1:
        return "--full-auto can't be combined with --parallel above 1 (each window asks you questions)."
    if args.include_opened and not (args.list or args.url):
        return "--full-auto can't be combined with --include-opened (the loop would offer the same jobs forever)."
    return None

def show_banner(mode: str, min_score) -> None:
    """The same header main.py prints, so you can see which profile this run loaded."""
    from datetime import datetime
    banner(active_profile_name(), mode, MODEL, load_resume().get("name", "unknown"), min_score,
           datetime.now().strftime("%a %Y-%m-%d %H:%M"), score_label="apply")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fill job applications in a browser. Submits only with --url and --submit, after you say y.")
    parser.add_argument("--top", type=int, default=APPLY_MAX_PER_RUN, help="most jobs to open this run")
    parser.add_argument("--min-score", type=float, default=MIN_SCORE)
    parser.add_argument("--days", type=int, default=STALE_AFTER_DAYS)
    parser.add_argument("--url", help="apply to this job (its URL in your database)")
    parser.add_argument("--set-url", nargs=2, metavar=("JOB_URL", "APPLY_URL"),
                        help="save the employer's own application link for a job")
    parser.add_argument("--include-opened", action="store_true", help="also offer jobs you opened but didn't finish")
    parser.add_argument("--recheck-links", action="store_true", help="search again for jobs marked 'no link found'")
    parser.add_argument("--login", nargs="?", const="linkedin", choices=["linkedin", "indeed"],
                        help="open the saved browser on a sign-in page so you can log in by hand")
    parser.add_argument("--parked", action="store_true", help="work through the jobs set aside because they needed you (--list shows them, --url picks one)")
    parser.add_argument("--list", action="store_true", help="show what would be filled; open nothing")
    parser.add_argument("--parallel", type=int, default=PARALLEL_JOBS, help="applications open at once, each in its own window (1 = one at a time here)")
    parser.add_argument("--submit", action="store_true", help="with --url: after you review the filled form, click Submit for you when you answer y (on Workday and other multi-page sites, once the form reaches its last page)")
    parser.add_argument("--full-auto", action="store_true", help="unattended: never ask you anything, park what needs you, and keep going: apply, scrape, repeat")
    parser.add_argument("--cycles", type=int, default=None, help="--full-auto: stop after this many scrapes (0 = apply to what is there and never scrape)")
    add_profile_arguments(parser)
    args = parser.parse_args()
    if args.cycles is not None and (not args.full_auto or args.cycles < 0):
        parser.error("--cycles needs --full-auto and a number of 0 or more")
    if args.submit and not args.url:
        parser.error("--submit needs --url: it submits one job you name, after you review it")
    if args.submit and (args.parked or args.list or args.full_auto):
        parser.error("--submit can't be combined with --parked, --list or --full-auto")
    apply_profile_arguments(args)
    runlog.start("apply", profile=active_profile_name())
    if args.full_auto:
        problem = full_auto_conflict(args)
        if problem:
            runlog.log("RUN", "refused", reason=problem)
            tag("APPLY", problem, "bad")
            finish(EXIT_ERROR)
        set_full_auto(True)
    show_banner("FULL-AUTO (unattended)" if args.full_auto else "FULL-AUTO", args.min_score)
    if not (args.list or args.set_url):   # these two only read or write one value: no browser, so no lock
        lock.acquire_or_exit(lock.FULL_AUTO if args.full_auto else lock.ATTENDED)
        control.reset()
        control.start_watcher()

    try:
        if args.login:
            login(args.login)
        elif args.parked:
            run_parked(args.top, args.url, args.list, min_score=args.min_score)
        else:
            if args.recheck_links:
                init_db()
                tag("APPLY", f"Cleared {forget_missing_links()} 'no link found' result(s).")
            if args.set_url:
                init_db()
                ok = set_apply_url(*args.set_url)
                tag("APPLY", "Saved." if ok else "That job URL isn't in the database.")
            else:
                if args.full_auto and not (args.list or args.url or args.top <= 0):
                    if not run_unattended_loop(args):   # apply, scrape, repeat until you stop it
                        finish(EXIT_ERROR)              # the circuit breaker ended it
                else:
                    run(args.top, args.min_score, args.days, args.include_opened, args.url, args.list, args.parallel, args.submit)
    except KeyboardInterrupt:
        request_stop()
    except Exception:
        log_end(EXIT_ERROR)   # the crash itself is logged by core/runlog.py, then Python prints it and exits 1
        raise
    finish(EXIT_STOPPED if stop_requested() else EXIT_OK)