"""New jobs from sites other than LinkedIn: is the posting still open? (LinkedIn is read from the page the description
fetch downloads.)

One extra request per job, so it only runs when CHECK_AVAILABILITY_OTHER_SITES is on, and only for jobs that already
passed the earlier rules. A site that doesn't say ("unknown") counts as open. The result is the same "closed" column the
LinkedIn fetch fills.
"""

import random
from datetime import date

import pandas as pd

from config.settings import CHECK_AVAILABILITY_OTHER_SITES, DESCRIPTION_FETCH_DELAY
from jobinfo.job_label import short_label
from runtime.stop_flag import stop_requested, wait as stop_wait
from still_open import indeed_browser, indeed_policy
from still_open.check_url import check_open
from views import ui


def mark_closed_elsewhere(df: pd.DataFrame, enabled: bool = CHECK_AVAILABILITY_OTHER_SITES, check=check_open,
                          delay=DESCRIPTION_FETCH_DELAY) -> pd.DataFrame:
    """Set df["closed"] = True for non-LinkedIn postings their site says are closed. Returns a copy."""
    df = df.copy()
    if "closed" not in df.columns:
        df["closed"] = False
    if not enabled:
        return df
    def worth_asking(url: str) -> bool:
        if indeed_policy.is_indeed(url) and indeed_policy.indeed_check_on():   # Indeed has its own switch and its own staleness rule
            return indeed_policy.is_stale(date.today(), None)   # a job scraped just now is not stale
        return enabled
    todo = [idx for idx, row in df.iterrows()
            if "linkedin.com" not in str(row.get("job_url", "")) and str(row.get("job_url", "")).startswith("http")
            and worth_asking(str(row["job_url"]))]
    if not todo:
        return df
    ui.tag("AVAILABILITY", f"Asking {len(todo)} job(s) on other sites whether they are still open.")
    try:
        return _ask_other_sites(df, todo, check, delay)
    finally:
        indeed_browser.close_indeed_browser()


def _ask_other_sites(df, todo, check, delay):
    for n, idx in enumerate(todo, start=1):
        if stop_requested():
            ui.tag("AVAILABILITY", "Stopped by you. The jobs not asked about yet are kept as open.", "warn")
            break
        row = df.loc[idx]
        status = check(row["job_url"])
        if status == "closed":
            df.at[idx, "closed"] = True
            ui.tag("AVAILABILITY", f"{n}/{len(todo)}: {short_label(row)}: closed", "warn")
        else:
            ui.tag("AVAILABILITY", f"{n}/{len(todo)}: {short_label(row)}: {'open' if status == 'open' else 'no answer, kept'}")
        if n < len(todo):
            stop_wait(random.uniform(*delay))
    return df
