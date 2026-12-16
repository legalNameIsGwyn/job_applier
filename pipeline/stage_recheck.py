"""Are the saved jobs that already have documents still open? Asks the sites, then you."""

from runtime.run_mode import full_auto
from config.settings import AVAILABILITY_ASK, AVAILABILITY_RECHECK, CHECK_AVAILABILITY
from still_open.manual_prompts import ask_about, can_ask
from still_open.recheck_saved import recheck_stored
from console.lines import decision, step
from runtime.soft_ctrl_c import soft_stop
from runtime.stop_flag import reset as reset_stop


def recheck_saved(scraped: set[str]) -> list:
    """Ask whether saved jobs that have documents are still open, and mark the closed ones.
    Jobs in this run's scrape are skipped (they were just seen). Never breaks a run.
    Returns the jobs the sites would not answer for (see ask_unanswered)."""
    if not (CHECK_AVAILABILITY and AVAILABILITY_RECHECK):
        return []
    step(None, "RE-CHECK", "Are the jobs that already have documents still open? Closed ones are marked so you skip them.")
    print()
    try:
        with soft_stop():
            return recheck_stored(skip_urls=scraped)["unanswered"]
    except Exception as e:
        decision("warn", f"re-check skipped: {e}")
        return []
    finally:
        reset_stop()


def ask_unanswered(rows: list) -> None:
    """After the summary, only when AVAILABILITY_ASK is on: open the link of each saved job no site would answer for,
    one at a time, and ask whether it is still open. Never breaks a run."""
    if not (rows and AVAILABILITY_ASK and can_ask()) or full_auto():   # unattended: nobody to ask
        return
    step(None, "CHECK YOURSELF", f"{len(rows)} saved job(s) could not be checked automatically. Each link opens in your browser; tell me if it is still open.")
    try:
        ask_about(rows, open_each=True)
    except Exception as e:
        decision("warn", f"manual check skipped: {e}")
