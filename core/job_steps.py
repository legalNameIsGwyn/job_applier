"""Steps that find.py (scrape) and tools.addjob (one link) both run for a job, so the two can't drift apart.

    score_and_blend(job, cal)         the model score blended with the keyword score, plus the detailed compatibility
    applicant_limit_reason(url, n)    a LinkedIn job with too many applicants (MAX_APPLICANTS), or None
    make_documents(job, review, ask)  the resume and cover letter for a job, and its row in the applications sheet

If you change how jobs are scored or how documents are made, change it here.
"""

import config.settings as _settings


def score_and_blend(job: dict, cal) -> tuple[dict, float, float, dict | None]:
    """(score, model score, keyword score, compat). The score's match_score is the final one: the model's, blended with
    the keyword score and tuned by your ratings (cal = db.calibrations.load_calibration()). Raises when the model fails."""
    from core.calibration import blend, keyword_score
    from core.compat import compute
    from core.scorer import score_job
    score = score_job(job["title"], job["company"], job["location"], job["description"])
    model = score["match_score"]
    keyword = keyword_score(job["title"], job["description"])
    score = {**score, "match_score": blend(model, keyword, cal)}
    return score, model, keyword, compute(job, score, score["match_score"])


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


def make_documents(job: dict, review: bool = False, ask=input) -> tuple[bool, int]:
    """(whether a folder was just made, sheet rows added). A folder that already exists only gets its sheet row."""
    from sheet.job_rows import add_job_row
    from documents.application_maker import choose_mode, create_application, job_folder
    folder = job_folder(job)
    if folder.exists():
        return False, int(add_job_row(job, folder.name))
    if not create_application(job, review=review, ask=ask):
        return False, 0
    return True, int(add_job_row(job, folder.name, choose_mode(job)[0]))
