"""Clicking Apply on several LinkedIn postings in a row: the pace, the retries, and when to stop.
Opt-in and low volume; see linkedin_page.py for the risk.
"""

import random
import time

from applying.links.linkedin_page import resolve_apply_link
from runtime import run_log
from views import ui


def resolve_links(context, job_urls: list[str], delay=(8, 20), sleep=time.sleep,
                  attempts: int = 3, allow_open=None, cooldown=None, max_checks: int = 3,
                  pause=None) -> dict[str, tuple[str, str | None]]:
    """{job_url: (outcome, url)} for each job. Stops at the first login wall (unless `cooldown` is given).

    A posting that errors out or gives "unknown" is tried up to `attempts` times, with a short pause between tries.
    If it still fails, its outcome is "unknown" (or "error"), which the caller leaves for the next run.

    The safety rails (all optional; without them this works exactly as before):
      allow_open()   called before every page open; False ends the lookups for now. That job and the rest are
                     left alone ("budget"): they are tried again later.
      cooldown(why)  --full-auto: a login wall or bot check does not end the lookups. `cooldown` waits (and returns
                     False if the run was stopped), then the SAME posting is tried again. After `max_checks` walls
                     on one posting the outcome is "blocked" (the caller parks it) and the lookups end.
      pause()        seconds to wait between postings (default: a random number inside `delay`).
    """
    results = {}
    for n, job_url in enumerate(job_urls, start=1):
        outcome, url, checks, end_here = "error", None, 0, False
        while True:   # once more for the same posting after a cooldown
            outcome, url = "error", None
            for attempt in range(1, max(1, attempts) + 1):
                if allow_open is not None and not allow_open():
                    outcome, url, end_here = "budget", None, True
                    break
                try:
                    outcome, url = resolve_apply_link(context, job_url)
                except Exception as e:
                    ui.tag("LINKEDIN", f"{job_url}: {type(e).__name__}: {e}")
                    outcome, url = "error", None
                if outcome not in ("unknown", "error"):
                    break
                if attempt < attempts:
                    ui.tag("LINKEDIN", f"Try {attempt} of {attempts} didn't work; trying again...")
                    wait = random.uniform(3, 6)
                    run_log.log("LINKEDIN", "pause", seconds=round(wait, 1), why="before trying again")
                    sleep(wait)
            if end_here or outcome != "login" or cooldown is None:
                break
            checks += 1
            run_log.log("LINKEDIN", "wall", job=job_url, checks=checks, allowed=max_checks)
            if checks >= max_checks:
                outcome, end_here = "blocked", True
                break
            if not cooldown(f"LinkedIn showed a login wall or check ({checks} of {max_checks} on this posting)"):
                outcome, end_here = "stopped", True
                break
        results[job_url] = (outcome, url)
        if outcome == "budget":
            ui.tag("LINKEDIN", "Not opening more LinkedIn pages for now; the rest are left for later.")
            break
        if outcome == "stopped":
            ui.tag("LINKEDIN", "Stopped while waiting.")
            break
        if outcome == "blocked":
            ui.tag("LINKEDIN", f"A login wall or check came up {checks} times on the same posting. Parking it and leaving "
                   "LinkedIn alone until the next cycle.", "bad")
            break
        if outcome == "login":
            ui.tag("LINKEDIN", "Not logged in (or LinkedIn wants verification). "
                     "Run  python apply.py --login  and sign in, then try again.")
            break
        ui.tag("LINKEDIN", f"{n}/{len(job_urls)} {outcome}" + (f": {url}" if url else ""))
        if n < len(job_urls):
            wait = pause() if pause is not None else random.uniform(*delay)
            run_log.log("LINKEDIN", "pause", seconds=round(wait, 1), why="between postings")
            sleep(wait)
    return results
