"""Re-score jobs that are already in the database. No scraping, no network except Ollama.
 
Use it after you change the prompt (config/prompts.py), your resume, the model, the filter
rules or the keyword lists, to see how the jobs you already have would score now.
It works on the active profile: --profile NAME, or DEFAULT_PROFILE in config/settings.py.
 
    python -m tools.rescore                  # every scored job, and any that failed before
    python -m tools.rescore --failed-only    # only jobs whose scoring failed
    python -m tools.rescore --include-filtered   # also re-check filtered jobs against the current rules
    python -m tools.rescore --include-unscored   # also score jobs this profile has never seen
                                                 # (for example jobs another profile scraped)
    python -m tools.rescore -n 20            # at most 20 jobs (oldest first)
    python -m tools.rescore --url <job url>  # one job
    python -m tools.rescore --yes            # don't ask for confirmation
 
Each job is saved as soon as it is scored, so Ctrl-C loses nothing. If the model fails on a
job that already had a score, the old score is kept. Your hand ratings are never touched.
"""

import argparse

from db.profile_cli import add_profile_arguments, select_profile_from_args
from pipeline.rescore import rescore

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Re-score jobs already in the database.")
    parser.add_argument("--failed-only", action="store_true", help="only jobs whose scoring failed")
    parser.add_argument("--include-filtered", action="store_true",
                        help="also re-check filtered jobs; ones that now pass the rules get scored")
    parser.add_argument("--include-unscored", action="store_true",
                        help="also score jobs this profile has never seen (e.g. scraped by another profile)")
    parser.add_argument("-n", "--limit", type=int, help="most jobs to re-score")
    parser.add_argument("--url", help="re-score just this job URL")
    parser.add_argument("-y", "--yes", action="store_true", help="don't ask for confirmation")
    add_profile_arguments(parser)
    args = parser.parse_args()
    select_profile_from_args(args)
    rescore(args.failed_only, args.include_filtered, args.url, args.limit, args.yes, args.include_unscored)
