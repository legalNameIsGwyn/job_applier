"""Which job of your database the open page belongs to."""

import re
from urllib.parse import parse_qsl, urlsplit

from sqlalchemy import select

from config.settings import DB_PATH
from db.apply_queries import get_candidates
from db.engine import session_scope
from db.models import Job

_TRACKING = re.compile(r"^(utm_.*|gh_src|lever-.*|source|src|ref|referrer|trk.*|refid|tracking.*|gclid|fbclid|t|iis|iisn|mode|step)$", re.I)
_FORM_PAGE = re.compile(r"/(apply|application|apply/.*)$", re.I)   # the form of a job is one step below its posting
_GREENHOUSE = re.compile(r"(^|\.)greenhouse\.io$", re.I)


def link_keys(url: str | None) -> set[tuple]:
    """What a link says about which job it is. Two links with a key in common are the same job. Empty for a site's front page."""
    try:
        parts = urlsplit(url or "")
        host = (parts.hostname or "").lower().removeprefix("www.")
    except ValueError:
        return set()
    if parts.scheme not in ("http", "https") or not host:
        return set()
    query = dict(parse_qsl(parts.query))
    path = _FORM_PAGE.sub("", parts.path.rstrip("/"))
    asked = tuple(sorted((k.lower(), v) for k, v in query.items() if not _TRACKING.match(k)))
    keys = {(host, path.lower(), asked)} if path or any(re.search(r"\d", v) for _k, v in asked) else set()
    number = query.get("gh_jid")   # a Greenhouse form inside the employer's own page: only its number is the same everywhere
    if _GREENHOUSE.search(host):
        on_board = re.search(r"/jobs/(\d+)", parts.path)
        number = number or query.get("token") or (on_board[1] if on_board else None)
    if number and number.isdigit():
        keys.add(("greenhouse", number))
    return keys


def find_job(urls: list[str], db_path=DB_PATH) -> dict | None:
    """The job these links (the page's, and its form's) belong to, as apply.py knows it. None when none or more than one fits."""
    wanted = set().union(*(link_keys(u) for u in urls))
    if not wanted:
        return None
    with session_scope(db_path) as s:
        rows = s.execute(select(Job.job_url, Job.apply_url, Job.duplicate_of_id).where(Job.job_url.is_not(None))).all()
    hits = [(job_url, copy) for job_url, apply_url, copy in rows if wanted & (link_keys(job_url) | link_keys(apply_url))]
    first = [job_url for job_url, copy in hits if copy is None] or [job_url for job_url, _copy in hits]
    if len(first) != 1:
        return None
    found = get_candidates(0, 0, set, url=first[0], db_path=db_path)
    return found[0] if found else None
