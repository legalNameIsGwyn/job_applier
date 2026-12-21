"""Sites that asked for a sign-in before: every other job there counts as needing one too (applying/sign_in.py).
Sites that stop bots the same way: a bot check there, or a job of theirs you chose to send yourself, and their other jobs go to you without
being opened (blocked). python -m tools.signin clear SITE lets the program try that site again, until it is stopped once more."""

import re
from urllib.parse import urlsplit

from sqlalchemy import or_, select

from applying.links.ats_detect import detect_ats
from applying.park_reasons import SIGN_IN, STOPS_BOTS
from config.settings import DB_PATH
from db.engine import session_scope
from db.models import Application, Job, SiteMark, utcnow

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


def blocked_in(s) -> set[str]:
    """Sites that stopped the bot: a bot check, or a job you chose to send yourself. After you cleared a site, only a job
    parked there since then counts (one you finish later from before doesn't)."""
    cleared = dict(s.execute(select(SiteMark.site, SiteMark.cleared_at)).all())
    rows = s.execute(select(Application.apply_url, Job.apply_url, Application.status, Application.updated_at).select_from(Job)
                     .join(Application, Application.job_id == Job.id)
                     .where(or_(Job.by_hand.is_(True), Application.park_reason.in_(STOPS_BOTS)))).all()
    found = set()
    for own, posted, status, when in rows:
        name = site(own or posted)
        if name and (name not in cleared or (status == "parked" and when is not None and when > cleared[name])):
            found.add(name)
    return found


def blocked(db_path: str = DB_PATH) -> set[str]:
    with session_scope(db_path) as s:
        return blocked_in(s)


def clear(name: str, db_path: str = DB_PATH) -> bool:
    """Let the program try this site again. False when it isn't one that stopped the bot."""
    name = name.strip().lower()
    with session_scope(db_path) as s:
        if name not in blocked_in(s):
            return False
        mark = s.get(SiteMark, name) or SiteMark(site=name)
        mark.cleared_at = utcnow()
        s.add(mark)
        return True
