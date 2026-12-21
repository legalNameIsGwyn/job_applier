"""The parked list: setting a job aside because it needs you, and working through those jobs later (apply.py --parked)."""

from collections import Counter

import config.apply_settings as _cfg
import db.tracking as tracking
from runtime.run_mode import full_auto
from applying.park_reasons import Blocked, SIGN_IN
from applying.sign_in import by_hand, needs_sign_in
from runtime.run_mode import set_parking
from applying.browser import open_profile
from applying.links.employer_links import target_for
from applying.run.notify import notify, ping
from applying.one_job import apply_to_job, check_open
from applying.terminal import ask_you, show_result, warn
from config.apply_settings import CHECK_STILL_OPEN
from config.settings import MAX_CONSECUTIVE_FAILURES, MIN_SCORE, STALE_AFTER_DAYS
from runtime import control_file
from console.job_card import fmt_score
from sheet.auto_sync import auto_sync
from runtime.stop_flag import request_stop
from db.apply_queries import parked_jobs
from db.writes import init_db, record_application, record_parked
from documents.naming import job_folder
from pipeline.rescore import rescore
from views import ui

PARKED_AFTER_RUN = getattr(_cfg, "PARKED_AFTER_RUN", "ask")


def park_job(job: dict, link: str, ats: str, blocked: Blocked, number: int, total: int, parked: list) -> None:
    """Put a job that needs you on the parked list, tell you (a terminal line, no beep), and remember it for this run's summary."""
    try:
        record_parked(job["job_url"], blocked.reason, blocked.detail, apply_url=link, ats=ats, questions=blocked.questions)
    except Exception as e:   # a database hiccup must not stop the run; the job is simply offered again next time
        ui.note(f"(couldn't save it to the parked list: {e})")
    parked.append(dict(title=job["title"], company=job["company"], reason=blocked.reason, detail=blocked.detail, job_url=job["job_url"]))
    notify(dict(number=number, total=total, title=job["title"], company=job["company"], state="parked",
                reason=str(blocked), url=link))


def show_parked_summary(parked: list[dict]) -> None:
    """The closing block of a run: what was set aside this run and why, and how many jobs wait on the list in all."""
    if not parked:
        return
    ui.show()
    ui.heading("PARKED")
    reasons = Counter(p["reason"] for p in parked)
    ui.tag("APPLY", f"{len(parked)} job(s) parked this run: " + ", ".join(f"{n} {r}" for r, n in reasons.most_common()), "warn")
    for p in parked:
        ui.decision("warn", f"{p['title']} - {p['company']}: {p['reason']}" + (f" ({p['detail'][:80]})" if p["detail"] else ""))
    try:
        waiting = len(parked_jobs())
    except Exception:
        waiting = len(parked)
    ui.note(f"{waiting} job(s) are waiting on the parked list in total.")


def offer_parked(parked: list[dict]) -> None:
    """After a normal run: do the jobs parked in this run now? PARKED_AFTER_RUN = "ask" (y/n), "auto" (no question) or "never"."""
    parked = [p for p in parked if p["reason"] != SIGN_IN]   # you apply to those yourself
    mode = str(PARKED_AFTER_RUN).strip().lower()
    if not parked or mode == "never" or full_auto():   # unattended: nobody to ask, so the jobs stay parked
        return
    if mode != "auto":   # "ask", and anything unrecognised
        ui.show()
        ping()   # a question is waiting for you
        try:
            reply = ask_you(f"Do the {len(parked)} job(s) parked in this run now? (y/n): ")
        except (KeyboardInterrupt, EOFError):
            reply = ""
        if not reply.strip().lower().startswith("y"):
            ui.note("Okay. Run  python apply.py --parked  whenever you are ready.")
            return
    run_parked(len(parked), only={p["job_url"] for p in parked})


def refresh_old_parked(jobs: list[dict], min_score: float) -> list[dict]:
    """Start of a --parked run: a job parked longer than STALE_AFTER_DAYS is checked still open, then scored again.
    Closed ones leave the list as 'closed'; ones that now score below min_score leave it as 'skipped'.
    Returns the jobs that stay, best score first."""
    from datetime import timedelta
    from db.models import utcnow
    from db.rescore_queries import jobs_for_rescore

    cutoff = utcnow() - timedelta(days=STALE_AFTER_DAYS)
    old = [j for j in jobs if j.get("parked_at") and j["parked_at"] < cutoff]
    if not old:
        return jobs
    ui.show()
    ui.tag("APPLY", f"{len(old)} parked job(s) are older than {STALE_AFTER_DAYS} days: checking they are still open, then scoring them again.")
    gone, streak = set(), 0
    for job in old:
        name = f"{job['title']} - {job['company']}"
        link, ats, reason = target_for(job)
        if reason:
            continue   # it can't be opened anyway; the open step below says why
        if CHECK_STILL_OPEN and check_open(link) == "closed":
            ui.decision("bad", f"{name}: closed, the posting is no longer open")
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
            ui.decision("skip", f"{name}: score {before:g} -> {new:g}, below {min_score:g}: removed from the parked list")
            gone.add(job["job_url"])
        else:
            job["match_score"] = new
            ui.decision("ok", f"{name}: still open, score {before:g} -> {new:g}")
    return sorted((j for j in jobs if j["job_url"] not in gone), key=lambda j: -j["match_score"])


def run_parked(limit: int, url: str | None = None, list_only: bool = False, only: set | None = None, min_score: float = MIN_SCORE, sign_in_only: bool = False) -> None:
    """apply.py --parked: the jobs set aside earlier, best score first. You are here, so a blocker asks you
    instead of parking the job again."""
    init_db()
    set_parking(False)
    if not list_only:
        auto_sync()
    jobs = sorted(parked_jobs(url), key=lambda j: (needs_sign_in(j), -j["match_score"]))   # sign-ins last; ties stay oldest first
    if sign_in_only and not url:
        jobs = [j for j in jobs if needs_sign_in(j) and not by_hand(j)]   # those you send yourself are never opened
    elif not url and not list_only:
        others = [j for j in jobs if not needs_sign_in(j)]
        if len(others) < len(jobs):
            ui.note(f"{len(jobs) - len(others)} job(s) that need you to sign in are left out. Discord gives you their links: /show sign-in jobs. "
                    "Or sign in in the program's window:  python apply.py --parked --sign-in")
        jobs = others

    if only is not None:   # offer_parked: just the jobs parked in the run that just ended
        jobs = [j for j in jobs if j["job_url"] in only]

    if not jobs:
        ui.tag("APPLY", "That job isn't on the parked list." if url else "No parked jobs to open.")
        return
    
    if not list_only and limit > 0:
        jobs = refresh_old_parked(jobs, min_score)   # old jobs: still open? still worth it?
        if not jobs:
            ui.tag("APPLY", "No parked jobs left after the check.")
            return
        
    ui.heading("PARKED")

    for job in jobs:
        ui.show()
        ui.job_head(f"{fmt_score(job['match_score'])}  {job['title']}", job["company"], job["apply_url"] or job["job_url"])
        why = job["reason"] + (f" ({job['detail'][:80]})" if job["detail"] else "")
        ui.decision("warn", f"{why}; parked {job['tries']} time(s)")
        for q in job["questions"]:
            ui.note(f"- {' '.join(q['label'].split())[:100]}" + (" (drafted: read it)" if q.get("draft") else f" ({q['why'][:60]})" if q.get("why") else ""))
    ui.show()
    ui.tag("APPLY", f"{len(jobs)} job(s) on the parked list.")
    if list_only or limit <= 0:
        return

    ready = []   # the first `limit` jobs that can be opened; closed or unfillable ones don't use up the count
    for job in jobs:
        if len(ready) >= limit:
            break
        name = f"{job['title']} - {job['company']}"
        link, ats, reason = target_for(job)
        if reason:
            ui.decision("skip", f"{name}: skipped, {reason} (it stays parked)")
            continue
        status = check_open(link) if CHECK_STILL_OPEN else "open"
        if status == "closed":
            ui.decision("bad", f"{name}: closed, the posting is no longer open")
            record_application(job["job_url"], "closed", apply_url=link, ats=ats)
            continue
        if status == "maybe_closed":
            warn(f"{name}: the page text mentions the job being closed. Check it when the form opens.")
        ready.append((job, link, ats))
    if not ready:
        ui.tag("APPLY", "Nothing on the parked list can be opened right now.")
        return

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        ui.tag("APPLY", "Playwright isn't installed. Run:  pip install playwright   then   playwright install chromium")
        return

    finished = 0
    with sync_playwright() as p:
        context = open_profile(p)
        try:
            for number, (job, link, ats) in enumerate(ready, 1):
                if not control_file.checkpoint(f"before parked job {number}/{len(ready)}"):
                    ui.tag("APPLY", "Stopped. The rest stay on the parked list.")
                    break
                ui.step(None, "APPLYING", right=f"parked {number}/{len(ready)}  score {fmt_score(job['match_score'])}")
                ui.show()
                ui.job_head(job["title"], job["company"], link)
                ui.note(f"It was parked because: {job['reason']}" + (f" ({job['detail'][:80]})" if job["detail"] else ""))
                try:
                    status = apply_to_job(context, job, link, ats)
                except KeyboardInterrupt:
                    ui.show()
                    request_stop()
                    ui.tag("APPLY", "Stopped. The rest stay on the parked list.")
                    break
                except Exception as e:
                    ui.decision("bad", f"failed: {e} (it stays parked)")
                    continue
                if status == "opened":   # you pressed Enter, "not yet"
                    ui.decision("skip", "not yet: it stays on the parked list")
                    continue
                record_application(job["job_url"], status, apply_url=link, ats=ats)
                if status == "applied":
                    try:
                        tracking.log_applied(job["job_url"], ats=ats, folder=job_folder(job).name)
                    except Exception as e:   # tracking must never break applying
                        ui.note(f"(couldn't start tracking: {e})")
                finished += 1
                show_result(status)
        finally:
            context.close()
    ui.show()
    try:
        waiting = len(parked_jobs())
    except Exception:
        waiting = "?"
    ui.tag("APPLY", f"{finished} parked job(s) finished. {waiting} still on the parked list.")
    auto_sync()
