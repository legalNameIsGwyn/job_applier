"""Downloading the full posting for jobs that came without a description (LinkedIn), slowly enough not to be blocked."""

import random

import pandas as pd

try:  # both are normally installed alongside jobspy
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    requests = None
    BeautifulSoup = None

from config.settings import (
    CHECK_AVAILABILITY, DESCRIPTION_FETCH_ATTEMPTS, DESCRIPTION_FETCH_DELAY, RATE_LIMIT_BACKOFF_SECONDS,
    RATE_LIMIT_STOP_AFTER_JOBS,
)
from runtime.stop_flag import stop_requested, wait as stop_wait
from scraping.linkedin_page import (
    fetch_page, linkedin_job_id, page_says_closed, parse_applicants, parse_apply_link, parse_description,
    PostingGone, RateLimited, REQUEST_HEADERS,
)
from views import ui


def _is_blank(value) -> bool:
    return pd.isna(value) or not str(value).strip()


def _job_label(df: pd.DataFrame, idx, limit: int = 60) -> str:
    """'Title · Company' for the log, cut to `limit` characters."""
    parts = [str(df.at[idx, col]).strip() for col in ("title", "company")
             if col in df.columns and not _is_blank(df.at[idx, col])]
    label = " · ".join(parts) or str(df.at[idx, "job_url"])
    return label if len(label) <= limit else label[:limit - 1].rstrip() + "…"


def _say_nothing_to_download(df: pd.DataFrame) -> None:
    blank = [idx for idx, row in df.iterrows() if _is_blank(row["description"])]
    if df.empty:
        ui.tag("SCRAPER", "Nothing to download: no jobs are left after the pre-filter.")
    elif not blank:
        ui.tag("SCRAPER", f"Nothing to download: all {len(df)} job(s) already came with a description "
                          "(Indeed and most other sites include it in the search results; only LinkedIn pages are fetched separately).")
    else:
        ui.tag("SCRAPER", f"Nothing to download: {len(blank)} job(s) have no description, but they are not on LinkedIn, "
                          "so there is no page to fetch it from. They are skipped.", "warn")


def _fetch_with_retries(session, job_id: str, tries: int, min_delay: float, max_delay: float) -> tuple[str, str, bool, bool]:
    """One posting, up to `tries` times. Returns (the page, its description, rate limited on the last try, closed)."""
    page, text, limited, closed = "", "", False, False
    for attempt in range(1, tries + 1):
        limited = False
        try:
            page = fetch_page(session, job_id)
        except PostingGone:
            closed = CHECK_AVAILABILITY
            break
        except RateLimited:
            limited = True
            if attempt < tries:
                ui.tag("SCRAPER", f"Rate limited (429), waiting {RATE_LIMIT_BACKOFF_SECONDS * attempt}s... (try {attempt}/{tries})", "warn")
                if stop_wait(RATE_LIMIT_BACKOFF_SECONDS * attempt):
                    break
            continue
        except requests.RequestException as e:
            ui.tag("SCRAPER", f"Could not fetch the page (try {attempt}/{tries}): {e}", "warn")
            page = ""
        if CHECK_AVAILABILITY and page and page_says_closed(page):
            closed = True
            break
        text = parse_description(page) if page else ""
        if text:
            break
        if attempt < tries and stop_wait(random.uniform(min_delay, max_delay)):
            break
    return page, text, limited, closed


def fill_missing_descriptions(
    df: pd.DataFrame, min_delay: float = DESCRIPTION_FETCH_DELAY[0], max_delay: float = DESCRIPTION_FETCH_DELAY[1]
) -> pd.DataFrame:
    """Fetch the description from each LinkedIn job page that lacks one.

    Requests are spaced out to avoid rate limiting. Each job gets up to
    DESCRIPTION_FETCH_ATTEMPTS tries (a 429, a failed request or a page with no
    description text each use one); a job that still has no description keeps
    an empty one, which the caller skips and retries on the next run, and the
    fetcher moves on to the next job. Only if RATE_LIMIT_STOP_AFTER_JOBS is set
    and that many jobs in a row end on a 429 does fetching stop for the run.
    Returns a copy of df; the index must be unique.
    """
    df = df.copy()
    if "description" not in df.columns:
        df["description"] = ""
    df["description"] = df["description"].astype(object)
    
    if "applicants" not in df.columns:
        df["applicants"] = pd.Series([None] * len(df), index=df.index, dtype=object)
    if "closed" not in df.columns:
        df["closed"] = False   # set to True for postings LinkedIn says are closed (see CHECK_AVAILABILITY)

    missing = [
        idx
        for idx, row in df.iterrows()
        if _is_blank(row["description"]) and "linkedin.com" in str(row.get("job_url", ""))
    ]
    if not missing:
        _say_nothing_to_download(df)
        return df

    if requests is None or BeautifulSoup is None:
        ui.tag("SCRAPER", "'requests' and 'beautifulsoup4' are needed to fetch descriptions: "
                 "pip install requests beautifulsoup4")
        return df

    ui.tag("SCRAPER", f"Fetching {len(missing)} LinkedIn descriptions "
             f"(~{int(len(missing) * (min_delay + max_delay) / 2)}s, spaced out to avoid rate limits)")

    session = requests.Session()
    session.headers.update(REQUEST_HEADERS)
    filled = 0
    tries = max(1, int(DESCRIPTION_FETCH_ATTEMPTS))
    gave_up = 0
    limited_in_a_row = 0   # jobs in a row that ended on a 429

    for n, idx in enumerate(missing, start=1):
        if stop_requested():
            break
        job_id = linkedin_job_id(str(df.at[idx, "job_url"]))
        if not job_id:
            continue
        label = _job_label(df, idx)
        ui.tag("SCRAPER", f"Fetching {n}/{len(missing)}: {label}")
        page, text, limited, closed = _fetch_with_retries(session, job_id, tries, min_delay, max_delay)
        if stop_requested() and not text and not closed:
            break   # stopped mid-job: nothing is saved for it and it is retried next run
        if closed:   # no more tries, and nothing to retry next run
            df.at[idx, "closed"] = True
            limited_in_a_row = 0
            ui.tag("SCRAPER", "The posting is closed.", "warn")
            stop_wait(random.uniform(min_delay, max_delay))
            continue
        link = parse_apply_link(page) if page else None  # usually absent: LinkedIn hides it
        count = parse_applicants(page) if page else None
        if not text:
            gave_up += 1
            why = "rate limited" if limited else "no description on the page"
            ui.tag("SCRAPER", f"No description after {tries} tries ({why}); it will be retried next run.", "warn")
            limited_in_a_row = limited_in_a_row + 1 if limited else 0
            if RATE_LIMIT_STOP_AFTER_JOBS and limited_in_a_row >= RATE_LIMIT_STOP_AFTER_JOBS:
                ui.tag("SCRAPER", f"LinkedIn rate limited {limited_in_a_row} jobs in a row. Stopping description "
                         "fetching; wait a while and re-run to pick up the rest.", "warn")
                break
        else:
            limited_in_a_row = 0

        if text:
            df.at[idx, "description"] = text
            filled += 1
            ui.tag("SCRAPER", f"Got the description ({len(text):,} characters)"
                   + (f" · {count} applicants" if count is not None else ""), "ok")

        if count is not None:
            df.at[idx, "applicants"] = count

        # If the page does carry the employer's apply link, keep it (unless JobSpy already gave one).
        if link:
            if "job_url_direct" not in df.columns:
                df["job_url_direct"] = None
                df["job_url_direct"] = df["job_url_direct"].astype(object)
            if _is_blank(df.at[idx, "job_url_direct"]):
                df.at[idx, "job_url_direct"] = link
        stop_wait(random.uniform(min_delay, max_delay))

    if stop_requested():
        ui.tag("SCRAPER", "Stopped by you. The jobs not fetched yet are retried next run.", "warn")

    closed_now = int(df.loc[missing, "closed"].sum())
    ui.tag("SCRAPER", f"Got descriptions for {filled}/{len(missing)} jobs"
             + (f" ({closed_now} closed)" if closed_now else "")
             + (f" ({gave_up} still missing after {tries} tries; they are retried next run)" if gave_up else ""))
    return df
