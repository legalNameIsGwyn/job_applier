"""The cheap skip rules that run before the (slow) model scoring.

filter_reason(title, company) is the early check. It needs no description, so it runs before any description is fetched.
Add the description and the years-of-experience check runs too. Each returns a short reason string, or None to keep the
job. Filtered jobs are saved with that reason (status "filtered", score 0), so they never get re-scraped and scored,
and you can still see why with `python -m tools.show_jobs --bottom`.

The lists and numbers live in config/filter_rules.py; edit them there.
"""

import re

from config.filter_rules import BLOCKED_COMPANIES, BLOCKED_TITLE_WORDS, LEVEL_SUFFIX_PATTERN, MAX_MIN_YEARS
from filtering.years_of_experience import min_years_required

_TITLE_RE = re.compile(r"(?<!\w)(?:" + "|".join(BLOCKED_TITLE_WORDS) + r")(?!\w)", re.I)
_LEVEL_RE = re.compile(LEVEL_SUFFIX_PATTERN, re.I)


def filter_reason(title: str, company: str, description: str | None = None) -> str | None:
    """Return why a job should be skipped, or None to keep it."""
    m = _TITLE_RE.search(title or "")
    if m:
        return f"Filtered: blocked title ('{m.group(0)}')"
    m = _LEVEL_RE.search(title or "")
    if m:
        return f"Filtered: higher-level title ('{m.group(0)}')"

    name = (company or "").lower()
    for blocked in BLOCKED_COMPANIES:
        if re.search(r"(?<!\w)" + re.escape(blocked) + r"(?!\w)", name):
            return f"Filtered: blocked company ('{blocked}')"

    if description:
        years = min_years_required(description)
        if years is not None and years > MAX_MIN_YEARS:
            return f"Filtered: requires {years}+ years of experience"
    return None
