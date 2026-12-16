"""Hand-rate a batch of jobs to check, and tune, how the scores are computed.

From the project folder:
    python -m tools.rating                  # rate 20 jobs you haven't rated yet
    python -m tools.rating -n 10            # a smaller batch
    python -m tools.rating --latest-only    # tune using ONLY this batch's ratings
    python -m tools.rating --report         # show the current calibration, no rating
    python -m tools.rating --reset          # start over: delete all ratings and fits (asks first)

Or from code:
    from rating.session import rate_jobs
    rate_jobs()                       # 20 new jobs

Every call:
  1. Picks jobs you have never rated, spread across the whole score range (so the
     tuning sees good, middling and poor matches), in shuffled order. The model's
     score is hidden while you rate, so it can't sway you.
  2. Saves each rating immediately, so quitting part-way loses nothing.
  3. ADDS your new ratings to all the earlier ones, re-fits the score calibration to
     the whole pool, and rewrites the scores of all jobs in the database with it.
     The new fit is appended to the history in calibration.json; earlier fits are kept.
     (--latest-only, or FIT_ON_ALL_RATINGS = False in config/settings.py, fits on just
     the newest batch instead.) --reset is the only way to start from nothing.
"""

import argparse

from db.profile_cli import add_profile_arguments, select_profile_from_args
from rating.calibration_report import show_calibration
from rating.session import DEFAULT_BATCH, rate_jobs, reset_ratings

if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Hand-rate jobs to check and tune the scores.")
    p.add_argument("-n", type=int, default=DEFAULT_BATCH, help=f"jobs per batch (default {DEFAULT_BATCH})")
    p.add_argument("--rerate", action="store_true", help="re-rate jobs you already rated (longest ago first)")
    p.add_argument("--latest-only", action="store_true", help="tune using only this batch's ratings")
    p.add_argument("--all-ratings", action="store_true", help="tune using every rating (overrides settings)")
    p.add_argument("--report", action="store_true", help="show the current calibration and exit")
    p.add_argument("--reset", action="store_true", help="delete this profile's ratings and fits (asks first)")
    add_profile_arguments(p)
    args = p.parse_args()
    select_profile_from_args(args)

    if args.reset:
        reset_ratings()
    elif args.report:
        show_calibration()
    else:
        latest = True if args.latest_only else (False if args.all_ratings else None)
        rate_jobs(args.n, latest_batch_only=latest, rerate=args.rerate)
