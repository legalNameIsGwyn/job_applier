"""Stage 1 of find.py: search the job sites, and leave out what was scored on an earlier run."""

from console.lines import say, step
from scraping.search import scrape_multiple_terms
from db.writes import get_scored_urls


async def scrape(site_names: list[str], search_terms: list[str], location: str, results_wanted: int, hours_old: int):
    """Stage 1: every search term on every site. Returns the unique postings (a DataFrame, empty when nothing was found)."""
    step("SCRAPE", f"Searching {', '.join(site_names)} for {len(search_terms)} search term(s) in {location}.")
    print()
    df = await scrape_multiple_terms(
        site_names=site_names,
        search_terms=search_terms,
        location=location,
        results_wanted=results_wanted,
        hours_old=hours_old,
    )
    return df if df.empty else df.drop_duplicates(subset="job_url").reset_index(drop=True)


def new_jobs(df):
    """The scraped postings this profile has not scored yet."""
    # Skip jobs scored on a previous run (failed ones are retried)
    already_scored = get_scored_urls()
    todo = df[~df["job_url"].isin(already_scored)].copy()
    print()
    say("found", f"{len(df)} unique jobs: {len(df) - len(todo)} already scored earlier, {len(todo)} new")
    return todo
