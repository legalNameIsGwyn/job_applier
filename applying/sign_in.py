"""Jobs that need you to sign in are never opened by themselves: Discord gives you the link and what you need, and you apply yourself.

A job needs a sign-in when its site is in SIGN_IN_SITES (Workday: an account for each employer), when it or another job on the same site
met a sign-in page before (db/sign_in_sites.py), or when you marked it (python -m tools.signin mark JOB). Jobs you chose to send yourself (by_hand: a site that stops bots, say)
are handed over the same way, and never opened again, not even by apply.py --sign-in. So are jobs that met a bot check, and every job on a
site that stopped the bot before (bot_site; python -m tools.signin clear SITE undoes that). Discord shows them
when nothing else is left, or after /show sign-in jobs. apply.py --sign-in opens them in the program's window, where you sign in and it fills.
"""

from sqlalchemy import select

import config.apply_settings as _cfg
from applying.park_reasons import SIGN_IN, STOPS_BOTS
from config.settings import DB_PATH
from db.engine import session_scope
from db.models import Job


def sign_in_sites() -> set[str]:
    return {str(s).lower() for s in (getattr(_cfg, "SIGN_IN_SITES", ("workday",)) or ())}


def needs_sign_in(job: dict, ats: str | None = None) -> bool:
    """job: a row of db.apply_queries or db.remote (reason, ats, and sign_in: marked, or on a site that asked before).
    Also True for a job you send yourself (by_hand): it goes the same way, to you."""
    return by_hand(job) or bool(job.get("sign_in")) or job.get("reason") == SIGN_IN or str(ats or job.get("ats") or "").lower() in sign_in_sites()


def by_hand(job: dict) -> bool:
    """You said you send this one yourself, it met a bot check, or its site stopped the bot before."""
    return bool(job.get("by_hand")) or job.get("reason") in STOPS_BOTS or bool(job.get("bot_site"))


def last(items: list, is_sign_in) -> tuple[list, list]:
    """(the others, the sign-in ones), each in the order they came."""
    signs = [item for item in items if is_sign_in(item)]
    return [item for item in items if not is_sign_in(item)], signs


def mark(job_url: str, on: bool = True, db_path: str = DB_PATH) -> bool:
    """You say this job needs a sign-in (on=False: it doesn't, unless its site always does). False if the job isn't in the database."""
    with session_scope(db_path) as s:
        job = s.scalar(select(Job).where(Job.job_url == job_url))
        if job is None:
            return False
        job.sign_in = on
        return True


def marked(db_path: str = DB_PATH) -> list[dict]:
    with session_scope(db_path) as s:
        return [dict(id=j.id, title=j.title, company=j.company, job_url=j.job_url) for j in s.scalars(select(Job).where(Job.sign_in.is_(True)).order_by(Job.id))]
