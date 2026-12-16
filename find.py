"""Main job scraper pipeline: scrape -> filter -> score -> save -> make documents.

Run it with:  python find.py
What to search for, which model to use and every other setting is in config/settings.py.
"""

import argparse
import asyncio

from config.settings import LOCATION, SEARCH_TERMS, SITES
from runtime import run_lock, run_log
from db.active_profile import active_profile_name
from db.profile_cli import add_profile_arguments, select_profile_from_args
from pipeline.run import run_pipeline

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scrape, filter, score and save jobs, then make documents.")
    add_profile_arguments(parser)
    args = parser.parse_args()
    select_profile_from_args(args)
    run_log.start("scrape", profile=active_profile_name())
    # Search terms, location and the other settings still come from config/settings.py (profiles: phase 2).
    run_lock.acquire_or_exit(run_lock.ATTENDED)   # refuses only while a --full-auto run is going
    asyncio.run(run_pipeline(
        site_names=SITES,
        search_term=SEARCH_TERMS,
        location=LOCATION,
    ))
    run_log.log("RUN", "end")
