"""Asking YOU whether a posting is still open, for the jobs no site would answer for."""

import sys
import webbrowser

from config.settings import DB_PATH
from console.layout import INDENT, link
from jobinfo.job_label import short_label
from still_open.recheck_saved import mark_jobs
from views import ui


def ask_about(rows: list, db_path=DB_PATH, ask=ui.ask, opener=webbrowser.open, open_each: bool = False) -> dict:
    """Walk through jobs the sites would not answer for and let YOU say whether each is still open.

    With open_each, each link is opened in your browser first, one job at a time.
    For every job: its link, then  o = still open · c = closed · b = open the link in your browser · s = skip for now
    · q = stop asking. 'o' and 'c' are saved like a re-check answer (a closed job is marked closed, an open one is not
    asked about again for AVAILABILITY_RECHECK_DAYS days). A skipped job is asked about again next run.
    Returns counts: open, closed, skipped.
    """
    counts = {"open": 0, "closed": 0, "skipped": 0}
    for n, row in enumerate(rows, start=1):
        url = row["job_url"]
        ui.show()
        ui.tag("CHECK YOURSELF", f"{n}/{len(rows)}: " + short_label({"title": row["title"], "company": row["company"], "job_url": url}))
        ui.show(INDENT + "  " + link(url))
        if open_each:
            opener(url)
        while True:
            try:
                answer = ask("   Still open?  [o]pen  [c]losed  [b]rowser  [s]kip  [q]uit > ").strip().lower()[:1] or "s"
            except (EOFError, KeyboardInterrupt):
                answer = "q"
            if answer == "b":
                opener(url)
                continue
            if answer in ("o", "c", "s", "q"):
                break
            ui.show("   Type o, c, b, s or q.")
        if answer == "q":
            counts["skipped"] += len(rows) - n + 1
            break
        if answer == "s":
            counts["skipped"] += 1
        else:
            mark_jobs([url], "closed" if answer == "c" else "open", db_path)
            counts["closed" if answer == "c" else "open"] += 1
    ui.tag("CHECK YOURSELF", f"{counts['open']} open, {counts['closed']} closed, {counts['skipped']} skipped.")
    return counts


def can_ask() -> bool:
    """Only ask when someone is at the keyboard (not in a scheduled or piped run)."""
    return bool(sys.stdin and sys.stdin.isatty())
