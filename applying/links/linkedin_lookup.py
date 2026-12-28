"""Finding employer links by clicking Apply on LinkedIn, in your logged-in browser (LINKEDIN_CLICK_APPLY)."""

import config.apply_settings as _cfg
from applying.links.employer_links import follow_freehire_link, leads_to_linkedin, linkedin_page
from applying.links.link_markers import EASY_APPLY, NO_LINK
from runtime.run_mode import full_auto
from applying.park_reasons import Blocked, BOT_CHECK
from applying.browser import open_profile
from applying.parked import park_job
from config.apply_settings import LINKEDIN_CLICK_ATTEMPTS, LINKEDIN_CLICK_DELAY, LINKEDIN_CLICK_MAX
from runtime import daily_limits, pacing, run_log
from runtime.stop_flag import stop_requested
from db.writes import record_application, set_apply_url
from scraping import freehire
from views import ui


def _is_waiting(job: dict) -> bool:
    """No link yet (never searched), or the board search found nothing. A freehire job may hold its LinkedIn link meanwhile."""
    link = job.get("apply_url")
    return leads_to_linkedin(job) and (not link or link == NO_LINK or freehire.is_freehire_link(job["job_url"]))


def resolve_via_linkedin(jobs: list[dict], parked: list | None = None) -> int:
    """Opt-in: click Apply on LinkedIn (in your logged-in browser) for jobs the board search missed, also freehire jobs
    that lead to LinkedIn.

    Limits (runtime/daily_limits.py): LINKEDIN_DAILY_MAX pages a day for every run together, and in --full-auto
    LINKEDIN_OPENS_PER_CYCLE pages per cycle. A login wall or bot check in --full-auto waits a cooldown and tries the
    same posting again; after LINKEDIN_CHECKS_BEFORE_PARK walls on it, that job is parked into `parked`."""
    from applying.links.linkedin_batch import resolve_links
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return 0
    for job in jobs:
        follow_freehire_link(job)   # already done when the board search ran
    waiting = [j for j in jobs if _is_waiting(j)]
    if not waiting:
        return 0
    allowed = daily_limits.linkedin_allowance()
    if allowed <= 0:
        ui.tag("APPLY", f"Not opening LinkedIn: {daily_limits.linkedin_limit_reason()}. {len(waiting)} posting(s) wait for their employer link.", "warn")
        run_log.log("APPLY", "LinkedIn lookups skipped", waiting=len(waiting), why=daily_limits.linkedin_limit_reason())
        return 0
    todo, pages = [], {}   # pages: job_url -> the LinkedIn posting to open
    for job in waiting:
        if len(todo) >= min(LINKEDIN_CLICK_MAX, allowed):
            break
        page = linkedin_page(job)
        if page:
            todo.append(job)
            pages[job["job_url"]] = page
    if not todo:
        return 0
    ui.tag("APPLY", f"Opening up to {len(todo)} LinkedIn posting(s) in your logged-in browser to find the employer link "
           f"({len(waiting)} waiting)...")
    with sync_playwright() as p:
        context = open_profile(p)
        try:
            results = resolve_links(
                context, list(dict.fromkeys(pages.values())), LINKEDIN_CLICK_DELAY, attempts=LINKEDIN_CLICK_ATTEMPTS,
                sleep=lambda seconds: pacing.wait_for(seconds, "between LinkedIn postings"),
                allow_open=lambda: not stop_requested() and daily_limits.take_linkedin_open(),
                cooldown=pacing.cooldown if full_auto() else None,
                max_checks=int(getattr(_cfg, "LINKEDIN_CHECKS_BEFORE_PARK", 3)), pause=pacing.linkedin_pause)
        finally:
            context.close()
    found = closed = retry_later = 0

    for job in todo:
        outcome, url = results.get(pages[job["job_url"]], ("login", None))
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
            park_job(job, pages[job["job_url"]], "linkedin", Blocked(BOT_CHECK, "LinkedIn showed a login wall or check "
                     f"{getattr(_cfg, 'LINKEDIN_CHECKS_BEFORE_PARK', 3)} times on this posting"),
                     todo.index(job) + 1, len(todo), parked if parked is not None else [])
            jobs.remove(job)
        elif outcome in ("unknown", "error"):   # still failing after every try: left unmarked for the next run
            retry_later += 1
    ui.tag("APPLY", f"Found {found} employer link(s) through LinkedIn."
             + (f" {closed} posting(s) are closed and were dropped." if closed else "")
             + (f" {retry_later} posting(s) didn't work after {LINKEDIN_CLICK_ATTEMPTS} tries and will be tried again next run."
                if retry_later else ""))
    return found
