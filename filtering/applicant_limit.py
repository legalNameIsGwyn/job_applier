"""Skip a LinkedIn job that already has too many applicants (MAX_APPLICANTS in config/settings.py)."""

import config.settings as _settings


def _missing(count) -> bool:
    """None, NaN or pandas' NA: the page showed no applicant count."""
    if count is None:
        return True
    try:
        return bool(count != count)   # NaN is the only value not equal to itself
    except TypeError:                 # pandas' NA can't be turned into a yes/no
        return True


def applicant_limit_reason(job_url: str, count) -> str | None:
    """Why to skip a LinkedIn job for its applicant count (None = keep it). count None or NaN = the page showed none."""
    limit = getattr(_settings, "MAX_APPLICANTS", None)
    if limit is None or "linkedin.com" not in job_url:
        return None
    if _missing(count):
        return None if getattr(_settings, "KEEP_UNKNOWN_APPLICANTS", True) else "no applicant count shown"
    if int(count) > limit:
        return f"{int(count)} applicants (limit {limit})"
    return None
