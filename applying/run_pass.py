"""One apply pass over the best jobs, and the unattended loop that repeats it (apply.py --full-auto)."""

import config.apply_settings as _cfg
import db.tracking as tracking
from applying.submit import policy
from applying.links.ats_detect import GENERIC_SITES
from runtime.run_mode import full_auto
from applying.park_reasons import Blocked, BOT_SITE, BY_HAND, FILL_ERROR, SIGN_IN, STOPS_BOTS
from runtime.run_mode import set_parking
from applying.browser import open_profile
from applying.links.employer_links import find_employer_links, target_for
from applying.links.linkedin_lookup import resolve_via_linkedin
from applying.run.scheduler import PassResult, run_loop
from applying.sign_in import by_hand, last, needs_sign_in
from applying.one_job import apply_to_job, check_open, document_files
from applying.parked import offer_parked, park_job, show_parked_summary
from applying.terminal import show_result, warn
from config.apply_settings import AUTO_FIND_LINKS, CHECK_STILL_OPEN, LINKEDIN_CLICK_APPLY
from config.settings import MAX_CONSECUTIVE_FAILURES
from runtime import control_file, daily_limits, pacing, run_log
from console.job_card import fmt_score
from filtering.title_company import filter_reason
from sheet.auto_sync import auto_sync
from runtime.stop_flag import request_stop, stop_requested
from db.apply_queries import get_candidates
from db.sign_in_sites import blocked, known, site
from db.writes import init_db, record_application
from db.active_profile import active_profile_name
from documents.naming import job_folder
from sheet.job_rows import handled_urls
from views import ui

PARALLEL_JOBS = getattr(_cfg, "PARALLEL_JOBS", 3)


def drop_filtered(jobs: list[dict]) -> list[dict]:
    """Leave out jobs the current filter rules would skip (title, company, years of experience, pay).
    Nothing is saved: they stay in the database as they are. `python -m tools.recheck_jobs --filters` marks them filtered for good."""
    keep = []
    for job in jobs:
        reason = filter_reason(job["title"], job["company"], job.get("description") or "", job.get("salary"))
        if reason:
            ui.decision("skip", f"skip: {job['title']} - {job['company']}: {reason.removeprefix('Filtered: ')}")
        else:
            keep.append(job)
    if len(keep) < len(jobs):
        ui.note(f"{len(jobs) - len(keep)} job(s) skipped by your current filters. "
                "Run  python -m tools.recheck_jobs --filters  to mark them filtered for good.")
    return keep


def split_sign_ins(ready: list[tuple]) -> tuple[list[tuple], list[tuple]]:
    """(the jobs to fill, those that need a sign-in or go to you), each (job, link, ats) in their order.
    A job on a site that stopped the bot before gets bot_site: it goes to you, never opened."""
    sites, walls = (known(), blocked()) if ready else (set(), set())
    for job, link, _ats in ready:
        if site(link) in walls:
            job["bot_site"] = True
    return last(ready, lambda r: needs_sign_in(r[0], r[2]) or site(r[1]) in sites)


def hand_over(signs: list[tuple], parked: list) -> None:
    """Jobs that need a sign-in go on the parked list without being opened: Discord gives you the link and what you need."""
    for number, (job, link, ats) in enumerate(signs, 1):
        if job.get("by_hand") or job.get("reason") in STOPS_BOTS:
            why = Blocked(BY_HAND, "you said you send it yourself")
        elif job.get("bot_site"):
            why = Blocked(BOT_SITE, f"{site(link)} stopped the bot before")
        else:
            why = Blocked(SIGN_IN, "not opened: you apply yourself")
        park_job(job, link, ats, why, number, len(signs), parked)
    yours = sum(by_hand(job) for job, _link, _ats in signs)
    if len(signs) > yours:
        ui.note(f"{len(signs) - yours} job(s) need you to sign in, so they are not opened. Discord gives you the link and what you need: /show sign-in jobs")
    if yours:
        ui.note(f"{yours} job(s) are yours to send (the site stops bots), so they are not opened. Discord gives you the link and what you need.")


def run(limit, min_score, days, include_opened=False, url=None, list_only=False, parallel=PARALLEL_JOBS, submit=False, sign_in_only=False) -> PassResult:
    """One apply pass. Returns a PassResult for the --full-auto loop: how many jobs got a status, whether too many
    failed in a row, and whether a stop ended the pass. Attended runs ignore it.
    Jobs that need a sign-in are parked without opening them (hand_over); sign_in_only=True (apply.py --sign-in) opens only them."""
    init_db()
    policy.reset_tally()
    policy.set_floor(min_score)   # AUTO_SUBMIT_MIN_SCORE = None follows this run's minimum score
    if url and not full_auto():   # you named this job yourself, so you are here: ask instead of parking (this is also how you sign in to an employer's Workday)
        set_parking(False)
    if not list_only:
        auto_sync()   # a status you typed in the sheet is saved before jobs are chosen
    jobs = get_candidates(min_score, days, handled_urls, include_opened, url)
    if not jobs:
        ui.tag("APPLY", "No jobs to apply to (score too low, nothing recent, or all already handled).")
        return PassResult()
    
    if not url:   # --url names a job on purpose, so it is never skipped
        jobs = drop_filtered(jobs)
        if not jobs:
            ui.tag("APPLY", "No jobs left to apply to after your current filters.")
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
        ui.show()
        ui.job_head(f"{fmt_score(job['match_score'])}  {job['title']}", job["company"], link or job["job_url"])
        status = check_open(link) if (CHECK_STILL_OPEN and not reason) else "open"
        if reason:
            ui.decision("skip", f"skip: {reason}")
        elif status == "closed":
            ui.decision("bad", "closed: the posting is no longer open")
            record_application(job["job_url"], "closed", apply_url=link, ats=ats)
            handled += 1
        else:
            ui.decision("ok", f"ready: {ats}{' (generic filler, best effort)' if ats in GENERIC_SITES else ''}")
            if status == "maybe_closed":
                warn("The page text mentions the job being closed. Not recorded as closed; check it when the form opens.")
            ready.append((job, link, ats))
    if not url:
        others, signs = split_sign_ins(ready)
        ready = [r for r in signs if not by_hand(r[0])] if sign_in_only and not full_auto() else others   # --sign-in at the keyboard: you sign in in the program's window
        if not list_only and ready is others:
            hand_over(signs, parked)
            handled += len(signs)
    ui.show()
    ui.tag("APPLY", f"{len(ready)} of {len(jobs)} job(s) can be filled" + (" that need a sign-in." if sign_in_only and not url else "."))

    if list_only or not ready or limit <= 0:
        show_parked_summary(parked)
        return PassResult(handled=handled)

    if parallel > 1 and len(ready[:limit]) > 1:
        from applying.run.parallel_launch import launch_all
        set_parking(False)   # the separate windows ask you instead of parking
        launch_all(ready[:limit], parallel, prepare=document_files)
        auto_sync()   # what the windows applied to goes into the sheet
        return PassResult(handled=handled)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        ui.tag("APPLY", "Playwright isn't installed. Run:  pip install playwright   then   playwright install chromium")
        if full_auto():
            raise RuntimeError("Playwright isn't installed")   # the loop must not carry on without a browser
        return PassResult(handled=handled)

    done = 0
    failures = 0       # jobs in a row whose filling crashed (--full-auto only)
    trouble = False
    batch = ready[:limit]
    with sync_playwright() as p:
        context = open_profile(p)
        try:
            for number, (job, link, ats) in enumerate(batch, 1):
                if not control_file.checkpoint(f"before job {number}/{len(batch)}"):
                    ui.tag("APPLY", "Stopped.")
                    break
                if not url:   # --url names a job on purpose, so the caps never hold it back
                    capped = daily_limits.cap_reason(active_profile_name(), ats)
                    if capped:
                        why, whole_day = capped
                        ui.decision("skip", f"skip: {job['title']} - {job['company']}: {why}")
                        run_log.log("APPLY", "held back by a cap", job=job["job_url"], ats=ats, why=why)
                        if whole_day:
                            ui.tag("APPLY", "Daily cap reached: no more applications today.", "warn")
                            break
                        continue
                if done and not pacing.between_jobs(full_auto()):
                    ui.tag("APPLY", "Stopped.")
                    break

                ui.step(None, "APPLYING", right=f"score {fmt_score(job['match_score'])}")
                ui.show()
                ui.job_head(job["title"], job["company"], link)
                try:
                    status = apply_to_job(context, job, link, ats, submit=submit)
                except KeyboardInterrupt:
                    ui.show()
                    request_stop()
                    ui.tag("APPLY", "Stopped.")
                    break
                except Blocked as b:
                    park_job(job, link, ats, b, number, len(batch), parked)
                    handled += 1
                    failures = 0
                    continue
                except Exception as e:
                    ui.decision("bad", f"failed: {e}")
                    run_log.log("ERROR", "apply failed", job=job["job_url"], ats=ats, message=str(e))
                    if full_auto():   # record it, or the loop would pick this job again and again
                        park_job(job, link, ats, Blocked(FILL_ERROR, " ".join(str(e).split())[:120]), number, len(batch), parked)
                        handled += 1
                        failures += 1
                        if failures >= MAX_CONSECUTIVE_FAILURES:
                            trouble = True
                            ui.tag("APPLY", f"{failures} failures in a row: ending this pass.", "bad")
                            break
                    continue
                record_application(job["job_url"], status, apply_url=link, ats=ats)
                handled += 1
                failures = 0
                if status in ("applied", "filled", "submitted-unverified"):
                    daily_limits.record_apply(active_profile_name(), ats)   # counts toward DAILY_APPLY_CAP and SITE_DAILY_CAPS
                if status == "applied":
                    try:
                        tracking.log_applied(job["job_url"], ats=ats, folder=job_folder(job).name)
                    except Exception as e:   # tracking must never break applying
                        ui.note(f"(couldn't start tracking: {e})")
                done += 1
                show_result(status)
        finally:
            context.close()
    ui.show()
    ui.tag("APPLY", f"Opened {done} application(s).")
    auto_sync()   # what was just applied to goes into the sheet
    show_parked_summary(parked)
    policy.show_summary()   # --full-auto: how many filled jobs would have been submitted

    offer_parked(parked)
    return PassResult(handled=handled, trouble=trouble, stopped=stop_requested())


def scrape_new_jobs() -> int:
    """One scrape-and-score run, the same as python find.py. Returns how many jobs were handled for the first time."""
    import asyncio
    from pipeline.run import run_pipeline   # imported here: only the loop needs it
    from config.settings import SEARCH_TERMS, SITES
    from scraping.locations import search_locations
    from db.writes import get_scored_urls
    before = len(get_scored_urls())
    asyncio.run(run_pipeline(site_names=SITES, search_term=SEARCH_TERMS, location=search_locations()))
    return len(get_scored_urls()) - before


def run_unattended_loop(args) -> bool:
    """--full-auto: apply, scrape, repeat. The rules (backoff, minimum gap, trouble, breaker) are in applying/run/scheduler.py.
    Each cycle gets its LinkedIn allowance (budget.start_cycle). False = the circuit breaker ended the run."""
    return run_loop(lambda: run(args.top, args.min_score, args.days, args.include_opened, None, False, 1, sign_in_only=args.sign_in),
                    scrape_new_jobs, profile=active_profile_name(), cycles=args.cycles, on_cycle=daily_limits.start_cycle)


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
