"""Puts the job of the open form in your database, when it isn't there yet, scored like any other job."""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from applying.links.ats_detect import detect_ats
from applying.links.link_markers import NO_LINK_MARKERS
from autofill.find_job import FORM_PAGE, TRACKING
from db.calibrations import load_calibration
from db.engine import session_scope
from db.models import Job
from db.writes import save_job, set_apply_url
from jobinfo.duplicates import load_known
from runtime import run_log
from scoring.score_one_job import score_and_blend
from sqlalchemy import select


def posting_link(url: str) -> str:
    """The link to save: the posting's, without what only says where you came from."""
    parts = urlsplit(url)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if not TRACKING.match(k)])
    return urlunsplit((parts.scheme, parts.netloc, FORM_PAGE.sub("", parts.path.rstrip("/")), query, ""))


def save_new(url: str, posting: dict, say) -> str:
    """The job_url of the job, now in the database. A job you already have from another site is used as it is."""
    link = posting_link(url)
    if not re.match(r"https?://", link):
        raise ValueError("this page has no link that can be saved")
    job = dict(posting, site=detect_ats(link) or "custom", job_url=link, apply_url=link)
    twin = load_known().duplicate_of(job)
    if twin and twin.get("job_url"):
        with session_scope() as s:
            known = s.scalar(select(Job.apply_url).where(Job.job_url == twin["job_url"]))
        if not known or known in NO_LINK_MARKERS:
            set_apply_url(twin["job_url"], link)
        run_log.log("AUTOFILL", "the same job from another site", job=twin["job_url"], url=link)
        return twin["job_url"]
    say("Scoring the job")
    score, model, keyword, compat = score_and_blend(job, load_calibration())
    save_job(job, score, model_score=model, keyword_score=keyword, compat=compat)
    with session_scope() as s:   # you are filling it in yourself: a run must never apply to it as well
        s.scalar(select(Job).where(Job.job_url == link)).by_hand = True
    return link
