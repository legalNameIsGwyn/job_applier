"""Which Indeed postings are worth opening in the browser.

Only stale jobs are looked at (see is_stale): added at least INDEED_STALE_DAYS days ago and not checked within that many
days. INDEED_BROWSER_CHECK in config/settings.py switches the whole check off.
"""

from datetime import date, datetime
from urllib.parse import urlsplit

import config.settings as _settings


def is_indeed(url: str | None) -> bool:
    try:
        return urlsplit(url or "").netloc.lower().endswith("indeed.com")
    except ValueError:
        return False


def indeed_check_on() -> bool:
    return bool(getattr(_settings, "INDEED_BROWSER_CHECK", True))


def stale_days() -> float:
    return float(getattr(_settings, "INDEED_STALE_DAYS", 14) or 0)


def as_day(value) -> date | None:
    """A date from a date, a datetime or "YYYY-MM-DD..." text; None when it isn't one."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def is_stale(added, checked, days: float | None = None, today: date | None = None) -> bool:
    """True when an Indeed job is worth opening: it was added at least `days` days ago AND was not checked within `days`
    days. `added` and `checked` are dates or "YYYY-MM-DD..." text. A date nobody knows counts as old, so the job is
    not skipped for want of one. days = 0 means every job."""
    days = stale_days() if days is None else days
    today = today or date.today()
    added, checked = as_day(added), as_day(checked)
    if added is not None and (today - added).days < days:
        return False
    if checked is not None and (today - checked).days < days:
        return False
    return True
