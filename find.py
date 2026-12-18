"""Hanapply's main pipeline: scrape -> filter -> score -> save -> make documents.

Run it with:  python find.py
What to search for, which model to use and every other setting is in config/settings.py.

    python find.py --location "Austin, TX"                            # search somewhere else, this run only
                                                                      # (instead of LOCATIONS / LOCATION)
    python find.py --location "Austin, TX" --location "Dallas, TX"    # several places, results merged
"""

import argparse
import asyncio

from config.settings import SEARCH_TERMS, SITES
from runtime import run_lock, run_log
from db.active_profile import active_profile_name
from db.profile_cli import add_profile_arguments, select_profile_from_args
from pipeline.run import run_pipeline
from scraping.locations import search_locations

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scrape, filter, score and save jobs, then make documents.")
    add_profile_arguments(parser)
    parser.add_argument("--location", action="append", metavar="PLACE",
                        help="search here instead of the profile's location, this run only (repeat it for several places)")
    args = parser.parse_args()
    select_profile_from_args(args)
    run_log.start("scrape", profile=active_profile_name())
    if args.location:   # a place with no address listed is applied to with your home address: say so up front
        from scoring.resume_loader import contact_for, load_resume
        from scraping.locations import same_place
        home = contact_for(load_resume()).get("location", "")
        for place in args.location:
            if not same_place(contact_for(load_resume(), place).get("location"), place):
                print(f"[LOCATION] resume.json lists no address for {place} (contact.addresses), so jobs found there "
                      f"are applied to with your {home} address.")
    # Search terms, location and the other settings still come from config/settings.py (profiles: phase 2).
    run_lock.acquire_or_exit(run_lock.ATTENDED)   # refuses only while a --full-auto run is going
    asyncio.run(run_pipeline(
        site_names=SITES,
        search_term=SEARCH_TERMS,
        location=args.location or search_locations(),
    ))
    run_log.log("RUN", "end")
