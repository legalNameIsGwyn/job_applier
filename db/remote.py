"""What the Discord bot reads and writes: parked jobs of every profile, and the answers you give for one job."""

import json

from sqlalchemy import select

from config.settings import DB_PATH
from db.engine import session_scope
from db.models import Application, Job, JobScore, Profile, utcnow
from db.query_helpers import json_dict, json_list
from db.tracking import log_applied
from db.writes import record_parked
from db.sign_in_sites import blocked_in, known_in, site

UNSURE = ("submitting", "submitted-unverified")   # Submit was pressed, and nobody knows yet whether it went through


def parked(app_id: int | None = None, db_path=DB_PATH) -> list[dict]:
    """Every parked job, oldest first, whichever profile it belongs to. app_id: just that one, whatever its status is."""
    with session_scope(db_path) as s:
        q = (select(Job, Application, Profile.name, JobScore.match_score).join(Application, Application.job_id == Job.id)
             .join(Profile, Profile.id == Application.profile_id)
             .outerjoin(JobScore, (JobScore.job_id == Job.id) & (JobScore.profile_id == Application.profile_id))
             .order_by(Application.parked_at, Application.id))
        q = q.where(Application.id == app_id) if app_id is not None else q.where(Application.status == "parked")
        sites, walls = known_in(s), blocked_in(s)
        return [dict(id=a.id, status=a.status, profile=profile, title=j.title, company=j.company, job_url=j.job_url,
                     link=a.apply_url or j.apply_url or j.job_url, score=score or 0.0, ats=a.ats, sign_in=bool(j.sign_in) or site(a.apply_url or j.apply_url) in sites, by_hand=bool(j.by_hand), bot_site=site(a.apply_url or j.apply_url) in walls, reason=a.park_reason or "", detail=a.park_detail or "",
                     tries=a.park_tries or 0, questions=json_list(a.park_questions), given=json_dict(a.given_answers), updated_at=a.updated_at, parked_at=a.parked_at)
                for j, a, profile, score in s.execute(q).all()]


def save_given(app_id: int, key: str, value: str, db_path=DB_PATH) -> None:
    """Remember your answer to one question of this job."""
    with session_scope(db_path) as s:
        app = s.get(Application, app_id)
        app.given_answers = json.dumps({**json_dict(app.given_answers), key: value}, ensure_ascii=False)


def skip_parked(app_id: int, db_path=DB_PATH) -> bool:
    """You don't want this job: it leaves the parked list. False if it isn't parked any more."""
    with session_scope(db_path) as s:
        app = s.get(Application, app_id)
        if app is None or app.status != "parked":
            return False
        app.status, app.note, app.updated_at = "skipped", "skipped from Discord", utcnow()
        return True


def finish_by_hand(app_id: int, status: str, db_path=DB_PATH, note: str = "you said so in Discord") -> bool:
    """You applied to this parked job yourself ("applied"), or saw that it is closed ("closed"). False if it isn't parked any more.
    note: who says so (the bot closes old postings that are gone)."""
    if status not in ("applied", "closed"):
        raise ValueError("status must be applied or closed")
    with session_scope(db_path) as s:
        app = s.get(Application, app_id)
        if app is None or app.status != "parked":
            return False
        app.status, app.note, app.updated_at = status, note, utcnow()
        url, ats, profile = s.get(Job, app.job_id).job_url, app.ats, app.profile_id
    if status == "applied":
        log_applied(url, ats=ats, db_path=db_path, profile_id=profile)
    return True


def settle(app_id: int, sent: bool, reason: str, db_path=DB_PATH) -> bool:
    """You looked whether an unconfirmed application went through. sent: it is applied and tracked; otherwise it is parked
    again with `reason`. False if it isn't unconfirmed any more."""
    with session_scope(db_path) as s:
        app = s.get(Application, app_id)
        if app is None or app.status not in UNSURE:
            return False
        url, ats, profile = s.get(Job, app.job_id).job_url, app.ats, app.profile_id
        if sent:
            app.status, app.note, app.updated_at = "applied", "you confirmed it in Discord", utcnow()
    if sent:
        log_applied(url, ats=ats, db_path=db_path, profile_id=profile)
    else:
        record_parked(url, reason, "you said it didn't go through", db_path=db_path)
    return True
