"""One scraped row: turning it into the plain job dict, and saving it when a rule, a blocker or a closed posting rejects it."""

import pandas as pd

from jobinfo.salary import format_salary
from db.writes import save_job


def clean(value) -> str:
    """Turn NaN/None from the DataFrame into an empty string."""
    return "" if pd.isna(value) else str(value)


def job_from_row(row) -> dict:
    """One DataFrame row -> the plain dict the database and scorer use."""
    return {
        "site": clean(row.get("site")) or "unknown",
        "job_url": clean(row.get("job_url")),
        "title": clean(row.get("title")),
        "company": clean(row.get("company")),
        "location": clean(row.get("location")),
        "description": clean(row.get("description")),
        "apply_url": clean(row.get("job_url_direct")),  # the employer's own link, when the board gives one
        "salary": format_salary(row.get("min_amount"), row.get("max_amount"), row.get("interval"), row.get("currency")),
        "search_location": clean(row.get("search_location")),   # which of your locations' searches found it
    }


def save_filtered(job: dict, reason: str) -> None:
    """Record a rule-filtered job (score 0, status 'filtered') so it is never re-scraped or re-scored."""
    save_job(job, {"match_score": 0.0, "matched_skills": [], "gaps": [reason]},
             status="filtered", model_score=0.0)


def save_blocked(job: dict, reason: str) -> None:
    """Record a hard blocker (clearance, citizenship): the reason only, never the description."""
    save_job({**job, "description": ""}, {"match_score": 0.0, "matched_skills": [], "gaps": [reason]},
             status="blocked", model_score=0.0)


def job_label(job: dict, limit: int = 60) -> str:
    """'Title · Company' for the log, cut to `limit` characters."""
    label = f"{job['title']} · {job['company']}"
    return label if len(label) <= limit else label[:limit - 1].rstrip() + "…"


CLOSED_REASON = "Posting is closed (auto-rejected)"


def save_closed(job: dict) -> None:
    """Record a closed posting (status 'closed', score 0, no description) so it is never re-fetched or re-scored."""
    save_job({**job, "description": ""}, {"match_score": 0.0, "matched_skills": [], "gaps": [CLOSED_REASON]},
             status="closed", model_score=0.0)


def short_reason(reason: str) -> str:
    """'Filtered: blocked title ('Senior')' -> 'blocked title ('Senior')'. Drops '(auto-rejected)' too."""
    reason = reason[len("Filtered: "):] if reason.startswith("Filtered: ") else reason
    return reason.replace(" (auto-rejected)", "")


def compat_text(compat: dict | None) -> str:
    """'64%' from the detailed compatibility (rough one as a fallback), or 'n/a'."""
    if not compat:
        return "n/a"
    pct = compat.get("detail_pct")
    if pct is None:
        pct = compat.get("pct")
    return "n/a" if pct is None else f"{pct:g}%"
