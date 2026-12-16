"""A summary of what the pipeline found, and what is waiting for you.

    python -m tools.summary                  # last 24 hours, printed in the terminal
    python -m tools.summary --days 7         # last week
    python -m tools.summary --html           # also save reports\\summary_<date>.html and open it
    python -m tools.summary --top 15 --min-score 6
    python -m tools.summary --profile it_support

Scores, ratings, "ready to apply", applications and the parked list are for the active profile; follow-ups cover
everything you have tracked. find.py prints this at the end of every run (SUMMARY_AFTER_RUN in
config/settings.py). Nothing here scrapes, scores or opens a browser; it only reads the database.
"""

import argparse

from db.profile_cli import add_profile_arguments, select_profile_from_args
from pipeline.summary import MIN_SCORE, print_summary, SUMMARY_DAYS, SUMMARY_TOP

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Summary of new jobs and what needs you.")
    parser.add_argument("--days", type=float, default=SUMMARY_DAYS, help="how far back 'new' reaches")
    parser.add_argument("--top", type=int, default=SUMMARY_TOP)
    parser.add_argument("--min-score", type=float, default=MIN_SCORE)
    parser.add_argument("--html", action="store_true", help="also save an HTML report and open it")
    add_profile_arguments(parser)
    args = parser.parse_args()
    select_profile_from_args(args)
    print_summary(args.days, args.top, args.min_score, html_report=args.html, open_it=args.html)
