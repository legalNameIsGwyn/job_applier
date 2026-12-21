"""Sites that asked for a sign-in before: every other job there counts as needing one too (applying/sign_in.py)."""

import re
from urllib.parse import urlsplit

from sqlalchemy import or_, select

from applying.links.ats_detect import detect_ats
from applying.park_reasons import SIGN_IN
from config.settings import DB_PATH
from db.engine import session_scope
from db.models import Application, Job

NEVER = {None, "greenhouse", "lever", "ashby", "linkedin", "indeed", "jobboard"}   # forms without an account, or no form at all


def site(url: str | None) -> str | None:
    """"schooljobs.com" for https://www.schooljobs.com/careers/...: the part all addresses of a site share. None where one job says nothing about the next."""
    if detect_ats(url) in NEVER:
        return None
    try:
        parts = (urlsplit(url).hostname or "").lower().split(".")
    except ValueError:
        return None
    if len(parts) < 2:
        return None
    long = len(parts) > 2 and len(parts[-1]) == 2 and len(parts[-2]) <= 3   # acme.co.uk, town.ca.us
    return ".".join(parts[-3:] if long else parts[-2:])


def known_in(s) -> set[str]:
    rows = s.execute(select(Application.apply_url, Job.apply_url).select_from(Job).outerjoin(Application, Application.job_id == Job.id)
                     .where(or_(Job.sign_in.is_(True), Application.park_reason == SIGN_IN))).all()
    return {found for urls in rows if (found := site(urls[0] or urls[1]))}


def known(db_path: str = DB_PATH) -> set[str]:
    with session_scope(db_path) as s:
        return known_in(s)
