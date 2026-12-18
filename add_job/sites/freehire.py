"""freehire job links: check them, clean them, and read the posting from freehire's public API (no sign-in).

Accepted: https://freehire.me/jobs/<slug> (tracking parameters are dropped), freehire's apply link
/api/v1/go/<slug>, and the API's own /api/v1/jobs/<slug>. All become https://freehire.me/jobs/<slug>, the
form the scraper stores, so the same job is never saved twice. Reading, searching and the apply redirect
live in scraping/freehire.py.
"""

from add_job.types import clean_text, IntakeError, Posting

NAME = "freehire"


def owns(host: str) -> bool:
    return host == "freehire.me" or host.endswith(".freehire.me")


def canonical(url: str) -> str:
    """https://freehire.me/jobs/<slug>"""
    from scraping import freehire
    link = freehire.canonical_link(url)
    if not link:
        raise IntakeError("That's a freehire link, but not to one job. Open the job so its own page shows, then copy "
                          "the link (it looks like freehire.me/jobs/python-developer-acme-1a2b).")
    return link


def posting_from_row(row: dict) -> Posting:
    """A Posting from one of scraping.freehire's rows (JobSpy's column names)."""
    from jobinfo.salary import format_salary
    salary = format_salary(row.get("min_amount"), row.get("max_amount"), row.get("interval"), row.get("currency"))
    posting = Posting(
        site=NAME, job_url=row["job_url"],
        title=clean_text(row.get("title")), company=clean_text(row.get("company")),
        location=clean_text(row.get("location")), description=row.get("description") or "",
        apply_url=row.get("job_url_direct") or None,   # empty on the free API; employer_links.target_for follows the apply link
        salary=salary or None, closed=bool(row.get("closed")),
    )
    source = row.get("freehire_source")
    if source and source != NAME:
        posting.notes.append(f"freehire found this job on {source}")
    return posting


def fetch(url: str) -> Posting:
    from scraping import freehire
    slug = freehire.slug_from_link(url)
    try:
        row = freehire.get_job(slug)
    except freehire.FreehireError as e:
        raise IntakeError(f"Couldn't read the posting from freehire ({e}). Check your connection.") from None
    if row is None:
        raise IntakeError("freehire has no such posting (the link may be wrong, or the posting was removed).")
    return posting_from_row(row)
