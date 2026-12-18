"""Searching the job sites with the JobSpy library (and freehire's public API): every search term on every site."""

import asyncio
import inspect

import pandas as pd
from jobspy import scrape_jobs

from config.settings import (
    AVAILABLE_SITES, COUNTRY_INDEED, DELAY_BETWEEN_SEARCH_TERMS, HOURS_OLD, LINKEDIN_JOBSPY_FETCH_DESCRIPTIONS,
    LINKEDIN_RESULTS_WANTED, RESULTS_WANTED,
)
from console.library_logs import route_library_logs
from scraping import freehire
from views import ui

# LinkedIn search results carry no job description unless asked to fetch each
# page (slower). The parameter name differs between jobspy versions, so pass
# whichever one this install supports.
_SCRAPE_PARAMS = inspect.signature(scrape_jobs).parameters
DESCRIPTION_KWARGS = {
    name: True
    for name in ("linkedin_fetch_description", "fetch_description")
    if name in _SCRAPE_PARAMS
}
route_library_logs()   # jobspy's own messages become [SCRAPER] lines
SCRAPE_CONFIG = {
    "results_wanted": RESULTS_WANTED,
    "hours_old": HOURS_OLD,
}


async def scrape_sites(
    site_name: str,
    search_term: str,
    location: str,
    results_wanted: int | None = None,
    hours_old: int | None = None,
) -> pd.DataFrame:
    """Scrape jobs from a specific site using JobSpy library."""
    config = SCRAPE_CONFIG.copy()
    if results_wanted is not None:
        config["results_wanted"] = results_wanted
    if hours_old is not None:
        config["hours_old"] = hours_old

    normalized_site = site_name.lower().replace(" ", "")
    if normalized_site == "linkedin":
        config["results_wanted"] = min(config["results_wanted"], LINKEDIN_RESULTS_WANTED)

    if normalized_site not in AVAILABLE_SITES:
        raise ValueError(f"Invalid site name. Must be one of: {AVAILABLE_SITES}")

    ui.tag("SCRAPER", f'Scraping {normalized_site}: "{search_term}" in {location}')

    if normalized_site == "freehire":   # not a JobSpy site: freehire has its own public API (scraping/freehire.py)
        try:
            df = await asyncio.to_thread(freehire.search, search_term, location,
                                         config["results_wanted"], config["hours_old"])
        except Exception as e:
            ui.tag("SCRAPER", f"Error scraping freehire: {e}")
            raise
        ui.tag("SCRAPER", f"Found {len(df)} jobs from freehire")
        return df

    try:
        # scrape_jobs is blocking, so run it in a worker thread; this is what
        # lets multiple sites actually scrape concurrently.
        df = await asyncio.to_thread(
            scrape_jobs,
            site_name=[normalized_site],
            search_term=search_term,
            location=location,
            country_indeed=COUNTRY_INDEED,
            **(DESCRIPTION_KWARGS if LINKEDIN_JOBSPY_FETCH_DESCRIPTIONS else {}),
            **config,
        )
        ui.tag("SCRAPER", f"Found {len(df)} jobs from {normalized_site}")
        return df

    except Exception as e:
        ui.tag("SCRAPER", f"Error scraping {normalized_site}: {e}")
        raise


async def scrape_multiple_sites(
    site_names: list[str],
    search_term: str,
    location: str,
    results_wanted: int | None = None,
    hours_old: int | None = None,
) -> pd.DataFrame:
    """Scrape multiple sites concurrently; one failing site doesn't sink the rest."""
    tasks = [
        scrape_sites(site, search_term, location, results_wanted, hours_old)
        for site in site_names
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    dfs = [r for r in results if isinstance(r, pd.DataFrame)]
    if not dfs:
        raise RuntimeError("No sites scraped successfully")

    combined_df = pd.concat(dfs, ignore_index=True)
    ui.tag("SCRAPER", f"Total jobs found across all sites: {len(combined_df)}")
    return combined_df


async def scrape_multiple_terms(
    site_names: list[str],
    search_terms: list[str],
    location: str,
    results_wanted: int | None = None,
    hours_old: int | None = None,
    delay_between_terms: float = DELAY_BETWEEN_SEARCH_TERMS,
) -> pd.DataFrame:
    """Run every search term across every site and merge the results.

    Terms run one after another (sites within a term run concurrently), with a
    short pause between them to stay friendly to the job sites. A term that
    fails is skipped rather than aborting the whole run. Duplicates (the same
    job showing up for several terms) are removed by job_url.
    """
    dfs = []
    for i, term in enumerate(search_terms):
        if i:
            await asyncio.sleep(delay_between_terms)
        try:
            df = await scrape_multiple_sites(site_names, term, location, results_wanted, hours_old)
        except Exception as e:
            ui.tag("SCRAPER", f'Skipping "{term}": {e}')
            continue
        df["search_term"] = term
        dfs.append(df)

    if not dfs:
        raise RuntimeError("No search term produced any results")

    combined = pd.concat(dfs, ignore_index=True)
    before = len(combined)
    combined = combined.drop_duplicates(subset="job_url").reset_index(drop=True)
    ui.tag("SCRAPER", f"{before} jobs across {len(dfs)} search terms -> {len(combined)} unique")
    return combined
