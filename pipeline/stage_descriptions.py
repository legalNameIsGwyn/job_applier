"""Stage 3 of find.py: download the full postings and drop the ones that are closed."""

import asyncio

import config.settings as _settings
from still_open.recheck_new import mark_closed_elsewhere
from scraping.descriptions import fill_missing_descriptions
from runtime.soft_ctrl_c import soft_stop
from runtime.stop_flag import reset as reset_stop, stop_requested
from pipeline.rows import job_from_row, job_label, save_closed
from views import ui


def drop_closed(todo):
    """Save and remove the jobs marked closed by the description fetch or the availability check.
    Returns (the remaining jobs, how many were closed)."""
    if "closed" not in todo.columns:
        return todo, 0
    gone = todo["closed"].fillna(False).astype(bool)
    for _, row in todo[gone].iterrows():
        job = job_from_row(row)
        ui.tag("FILTER", f"Removed: {job_label(job)}: the posting is closed", "bad")
        save_closed(job)
    return todo[~gone], int(gone.sum())


async def fetch_descriptions(todo):
    """Stage 3: the full posting, only for jobs that still need a score (saves requests on re-runs).
    Returns (the jobs that can be scored, how many were closed, how many had no description). The first one is None
    when you stopped the download and STOP_FETCH_THEN_SCORE is off: go straight to the summary."""
    ui.step("DESCRIPTIONS", "Downloading the full posting for each job that passed the pre-filter.")
    ui.show()
    with soft_stop():   # Ctrl-C here stops the download instead of waiting for it to finish
        todo = await asyncio.to_thread(fill_missing_descriptions, todo)
    if stop_requested():
        reset_stop()
        ui.show()
        if getattr(_settings, "STOP_FETCH_THEN_SCORE", True):
            ui.decision("warn", "fetch stopped: scoring the descriptions already downloaded")
        else:
            ui.decision("warn", "fetch stopped: skipping to the summary")
            return None, 0, 0
    with soft_stop():
        todo = await asyncio.to_thread(mark_closed_elsewhere, todo)   # other sites; off unless CHECK_AVAILABILITY_OTHER_SITES
    reset_stop()
    todo, closed_count = drop_closed(todo)

    # A job without a description can't be scored meaningfully. Skip it without
    # saving anything, so it is picked up again on the next run.
    has_desc = todo["description"].fillna("").astype(str).str.strip() != ""
    skipped = int((~has_desc).sum())
    if skipped:
        ui.show()
        ui.decision("warn", f"skipped: {skipped} job(s) have no description (retried next run)")
    todo = todo[has_desc]
    return todo, closed_count, skipped
