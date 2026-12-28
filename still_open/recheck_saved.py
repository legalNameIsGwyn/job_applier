"""Saved jobs that already have documents: is the posting still open?
(find.py, or  python -m tools.recheck_jobs --availability)
"""

import random
from datetime import date, timedelta

from config.settings import (
    AVAILABILITY_RECHECK_DAYS, DB_PATH, DESCRIPTION_FETCH_ATTEMPTS, DESCRIPTION_FETCH_DELAY,
    RATE_LIMIT_BACKOFF_SECONDS,
)
from console.layout import INDENT, link
from db.open_checks import delete_application, job_and_application_status, load_check_state, stamp_checked
from jobinfo.job_label import short_label
from runtime.stop_flag import stop_requested, wait as stop_wait
from sheet import file_io, job_rows
from still_open import indeed_browser, indeed_policy
from still_open.check_url import check_open
from views import ui

PROTECTED = ("applied", "skipped", "closed")   # an application row in one of these: leave the job alone


def pick_rows(csv_rows: list, db_jobs: dict, app_status: dict, tracked: set, skip: set,
              days: float = AVAILABILITY_RECHECK_DAYS, today: date | None = None,
              indeed_days: float | None = None) -> tuple[list, dict]:
    """Which CSV rows (jobs with documents and no status yet) to check. Returns (rows, why the others were left out).

    db_jobs: url -> (job id, last_checked datetime or None); app_status: job id -> applications.status.
    """
    today = today or date.today()
    out, left = [], {"this run": 0, "applied or handled": 0, "checked recently": 0, "Indeed, not stale yet": 0}
    for row in csv_rows:
        url = row["job_url"]
        job_id, stamp = db_jobs.get(url, (None, None))
        if url in skip:
            left["this run"] += 1
        elif url in tracked or app_status.get(job_id) in PROTECTED:
            left["applied or handled"] += 1
        else:
            last = stamp.date() if stamp else None
            if last is None and row.get("last_checked"):
                try:
                    last = date.fromisoformat(row["last_checked"][:10])
                except ValueError:
                    pass
            if indeed_days is not None and indeed_policy.is_indeed(url):
                # Indeed: only jobs added `indeed_days`+ days ago and not checked within that many days
                if indeed_policy.is_stale(row.get("date"), last, indeed_days, today):
                    out.append(row)
                else:
                    left["Indeed, not stale yet"] += 1
            elif days and last and (today - last) < timedelta(days=days):
                left["checked recently"] += 1
            else:
                out.append(row)
    return out, left


def check_with_retries(url: str, check=check_open, tries: int = DESCRIPTION_FETCH_ATTEMPTS,
                       backoff: float = RATE_LIMIT_BACKOFF_SECONDS, sleep=stop_wait, log=ui.tag) -> str:
    """open / closed / maybe_closed / unknown. A LinkedIn job that gets no answer (a 429, usually) is tried again after a wait;
    other sites are asked once, because 'unknown' from them is a real answer."""
    tries = max(1, int(tries)) if "linkedin.com" in url else 1
    status = "unknown"
    for attempt in range(1, tries + 1):
        status = check(url)
        if status != "unknown" or attempt == tries:
            break
        log("AVAILABILITY", f"No answer (try {attempt}/{tries}), waiting {backoff * attempt:g}s...", "warn")
        sleep(backoff * attempt)
        if stop_requested():
            break
    return status


def recheck_stored(skip_urls=(), db_path=DB_PATH, days: float = AVAILABILITY_RECHECK_DAYS, check=check_open,
                   delay=DESCRIPTION_FETCH_DELAY, sleep=stop_wait) -> dict:
    """Ask each saved job that has documents (a row in the CSV with no status) whether it is still open.

    Skipped: jobs in skip_urls (this run's scrape), jobs with an application row that is applied / skipped / closed,
    jobs you track, and jobs checked within `days` days (0 = never skip). A job found closed gets an applications row
    with status 'closed' (its score and documents stay) and 'closed' in a blank CSV status cell. Every answer stamps
    last_checked; a job that gives no clear answer (none, or a page that only mentions being closed) is left unstamped and
    is tried again next run. No cap.
    Returns counts: checked, closed, open, no_answer, and unanswered (the CSV rows without a clear answer, for ask_about).
    """
    from db.writes import record_application
    counts = {"checked": 0, "closed": 0, "open": 0, "no_answer": 0, "unanswered": []}
    if not file_io.sheet_enabled():
        ui.tag("AVAILABILITY", "CSV_LOG is off, so there is no list of jobs with documents to check.")
        return counts
    db_jobs, app_status, tracked = load_check_state(db_path)
    todo, left = pick_rows(job_rows.open_rows(), db_jobs, app_status, tracked, set(skip_urls), days,
                           indeed_days=indeed_policy.stale_days() if indeed_policy.indeed_check_on() else None)
    skipped = ", ".join(f"{n} {why}" for why, n in left.items() if n)
    ui.tag("AVAILABILITY", f"Re-checking {len(todo)} saved job(s) that have documents" + (f" (left out: {skipped})" if skipped else "") + ".")
    updates = {}
    try:
        for n, row in enumerate(todo, start=1):
            if stop_requested():
                break
            url = row["job_url"]
            label = short_label({"title": row["title"], "company": row["company"], "job_url": url})
            ui.tag("AVAILABILITY", f"Checking {n}/{len(todo)}: {label}")
            ui.show(INDENT + "  " + link(url))
            status = check_with_retries(url, check, sleep=sleep)
            if status == "unknown" and stop_requested():
                break   # stopped while waiting on this job: it is not counted and is checked again next run
            if status in ("unknown", "maybe_closed"):   # "maybe_closed" is only a warning: you decide
                counts["no_answer"] += 1
                counts["unanswered"].append(row)
                ui.tag("AVAILABILITY", ("No answer" if status == "unknown" else "The page mentions being closed, but that isn't certain")
                       + "; it will be checked again next run.", "warn")
            else:
                counts["checked"] += 1
                counts[status] += 1
                updates[url] = {"last_checked": date.today().isoformat()}
                stamp_checked(url, db_path)
                if status == "closed":
                    record_application(url, "closed", note="Posting is no longer open (found by the availability re-check)",
                                       db_path=db_path)
                    updates[url]["status"] = "closed"
                    ui.tag("AVAILABILITY", "The posting is closed. Marked closed.", "warn")
                else:
                    ui.tag("AVAILABILITY", "Still open.", "ok")
            if n < len(todo):
                sleep(random.uniform(*delay))
    finally:   # also on Ctrl-C: what was checked so far is written down
        job_rows.update_rows(updates)
        indeed_browser.close_indeed_browser()
    if stop_requested():
        ui.tag("AVAILABILITY", "Stopped by you. The jobs not checked yet are checked next run.", "warn")
    ui.tag("AVAILABILITY", f"{counts['open']} open, {counts['closed']} closed"
           + (f", {counts['no_answer']} gave no clear answer (retried next run)" if counts["no_answer"] else "") + ".")
    return counts


def mark_jobs(urls, as_status: str = "closed", db_path=DB_PATH) -> dict:
    """Mark jobs closed (or open again) by hand, for when you checked the posting yourself.

    closed: an applications row with status 'closed' and 'closed' in a blank CSV status cell.
    open:   removes a 'closed' mark (an applications row that says closed, and a CSV cell that says closed).
    A job you applied to is never changed. Both stamp last_checked. Returns counts: done, skipped.
    """
    from db.writes import record_application
    counts, updates = {"done": 0, "skipped": 0}, {}
    today = date.today().isoformat()
    for url in dict.fromkeys(u.strip() for u in urls if u.strip()):
        job, current = job_and_application_status(url, db_path)
        if current == "applied":
            counts["skipped"] += 1
            ui.tag("MARK", f"Left alone (you applied to it): {url}", "warn")
            continue
        if as_status == "closed":
            if job and not record_application(url, "closed", note="Marked closed by hand", db_path=db_path):
                counts["skipped"] += 1
                continue
            updates[url] = {"status": "closed", "last_checked": today}
        else:
            if current == "closed":
                delete_application(url, db_path)
            updates[url] = {"clear_status": "closed", "last_checked": today}
        if job:
            stamp_checked(url, db_path)
        counts["done"] += 1
        ui.tag("MARK", f"{'Marked closed' if as_status == 'closed' else 'Marked open again'}"
               + ("" if job else " (not in the database, so only the CSV was changed)") + f": {url}", "ok")
    job_rows.update_rows(updates)
    return counts
