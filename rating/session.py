"""Rating a batch of jobs: show, ask, save, then tune the scores on all your ratings."""

import random

from config.settings import DB_PATH, FIT_ON_ALL_RATINGS, RATING_BATCH_SIZE
from db import ratings as R
from db.active_profile import active_profile_name
from db.calibrations import DEFAULT_CALIBRATION
from db.writes import init_db
from rating.calibration_report import recalibrate
from rating.cards import print_card, show_full
from rating.duplicate_flow import ask_original, similar_jobs
from rating.selection import pick_batch
from scoring.calibration import apply_calibration_to_db

DEFAULT_BATCH = RATING_BATCH_SIZE  # all of these are set in config/settings.py
INSTRUCTIONS = """
Rate each job from 0 to 10 for how well it fits YOU:
    0 = I would never apply / not eligible     5 = maybe     10 = ideal
Type d to read the full posting, s to skip a job (it won't be offered again), q to stop and save.
Type x if it is the same posting as another job: it is marked a duplicate and left out of the tuning.
Scores are hidden so they don't influence you.
"""


def _ask_rating(ask, on_detail=None) -> float | None | str:
    """Returns a rating (0-10), None for skip, 'dup' for a duplicate, or 'quit'. d shows the full posting first."""
    while True:
        raw = ask("Your rating 0-10 (d = full posting, s = skip, x = duplicate, q = quit): ").strip().lower()
        if raw in ("q", "quit"):
            return "quit"
        if raw in ("x", "dup", "duplicate"):
            return "dup"
        if raw in ("s", "skip"):
            return None
        if raw in ("d", "desc", "full") and on_detail:
            on_detail()
            continue
        try:
            value = float(raw)
        except ValueError:
            print("  Enter a number from 0 to 10, or d / s / q.")
            continue
        if 0 <= value <= 10:
            return value
        print("  Enter a number from 0 to 10, or d / s / q.")


def rate_jobs(
    n: int | None = None,
    latest_batch_only: bool | None = None,
    db_path: str = DB_PATH,
    ask=input,
    show=print,
    seed: int | None = None,
    rerate: bool = False,
) -> dict | None:
    """Present n jobs to hand-rate, then re-tune the scores on your ratings.

    rerate=True offers jobs you already rated (your old rating and the model's score stay hidden;
    the ones rated longest ago come first). Skipping keeps the old rating; a new rating replaces it
    and the old one is kept as previous_rating.
    """
    n = n or DEFAULT_BATCH
    if latest_batch_only is None:
        latest_batch_only = not FIT_ON_ALL_RATINGS
    init_db(db_path)
    jobs = R.eligible_jobs(rerate, db_path)
    if not jobs:
        show("\nNo rated jobs to re-rate yet." if rerate else
             "\nNo unrated jobs to show. Run find.py to score more, then try again.")
        return None

    batch = pick_batch(jobs, n, random.Random(seed), rerate)
    if len(batch) < n:
        show(f"\nOnly {len(batch)} job(s) available (asked for {n}).")

    batch_id = R.next_batch_id(db_path)
    olds = {j["job_url"]: j["old_rating"] for j in batch if rerate}
    show(f"\n[PROFILE: {active_profile_name()}]" + ("  RE-RATING: give each job a fresh, independent rating." if rerate else ""))
    show(INSTRUCTIONS)
    pool = R.load_pool(db_path)
    rated = duplicates = 0
    changes = []
    for i, job in enumerate(batch, start=1):
        print_card(i, len(batch), job, show, similar_jobs(job, pool))
        answer = _ask_rating(ask, lambda job=job: show_full(job, show))
        if answer == "quit":
            break
        if answer == "dup":
            original = ask_original(job, pool, ask, show)
            R.mark_duplicate(job["job_url"], original["job_url"] if original else None, db_path)
            for other in pool:
                if other["job_url"] == job["job_url"]:
                    other["status"] = "duplicate"
            duplicates += 1
            continue
        R.save_rating(job["job_url"], answer, batch_id, rerate=rerate, db_path=db_path)
        if answer is not None:
            rated += 1
            if rerate:
                changes.append((olds[job["job_url"]], answer, job))

    show(f"\nSaved {rated} rating(s) in batch {batch_id}."
         + (f" Marked {duplicates} duplicate(s); they are left out of the tuning." if duplicates else ""))
    if changes:
        diffs = [abs(new - old) for old, new, _ in changes]
        show(f"Re-rating consistency: on average you moved {sum(diffs) / len(diffs):.1f} point(s) from your earlier rating "
             f"({sum(d == 0 for d in diffs)} of {len(diffs)} unchanged).")
        for old, new, j in sorted(changes, key=lambda c: -abs(c[1] - c[0]))[:3]:
            if old != new:
                show(f"  {old:g} -> {new:g}  {j['title'][:40]} - {j['company'][:22]}")
    return recalibrate(batch_id if latest_batch_only else None, db_path, show)


def reset_ratings(db_path: str = DB_PATH, ask=input, show=print) -> bool:
    """Delete this profile's ratings and calibration history; put its scores back on the default blend."""
    init_db(db_path)
    count = R.rating_count(db_path)
    show(f"This deletes all {count} ratings for profile '{active_profile_name()}' (including skipped jobs) "
         "and its calibration history, and puts its scores back on the default blend.")
    if ask("Type RESET to continue: ").strip() != "RESET":
        show("Cancelled. Nothing was changed.")
        return False
    R.reset_ratings(db_path)
    updated = apply_calibration_to_db(db_path, dict(DEFAULT_CALIBRATION))
    show(f"Done. Rescored {updated} jobs with the default blend. You can start rating from scratch.")
    return True
