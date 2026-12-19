"""Stage 1 of find.py: search the job sites (or read the links you gave), and leave out what was scored on an earlier run."""

import asyncio

import pandas as pd

from scraping.freehire import fetch_links
from scraping.search import scrape_multiple_terms
from db.writes import get_scored_urls
from views import ui


async def scrape(site_names: list[str], search_terms: list[str], locations: list[str], results_wanted: int,
                 hours_old: int):
    """Stage 1: every search term on every site, in every location. Returns the unique postings (a DataFrame, empty
    when nothing was found). Each row's search_location says which location's search found it first."""
    frames = []
    for location in locations:
        ui.step("SCRAPE", f"Searching {', '.join(site_names)} for {len(search_terms)} search term(s) in {location}.")
        ui.show()
        df = await scrape_multiple_terms(
            site_names=site_names,
            search_terms=search_terms,
            location=location,
            results_wanted=results_wanted,
            hours_old=hours_old,
        )
        if not df.empty:
            frames.append(df.assign(search_location=location))
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    return df.drop_duplicates(subset="job_url").reset_index(drop=True)   # a job found from two locations keeps the first


async def read_given_links(links: list[str]):
    """Stage 1 for --link and --links-file: the postings behind these freehire links, in the same form as scrape()."""
    ui.step("LINKS", f"Reading {len(links)} freehire link(s) you gave, instead of searching.")
    ui.show()
    return await asyncio.to_thread(fetch_links, links)


def new_jobs(df):
    """The scraped postings this profile has not scored yet."""
    # Skip jobs scored on a previous run (failed ones are retried)
    already_scored = get_scored_urls()
    todo = df[~df["job_url"].isin(already_scored)].copy()
    ui.show()
    ui.say("found", f"{len(df)} unique jobs: {len(df) - len(todo)} already scored earlier, {len(todo)} new")
    return todo
