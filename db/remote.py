"""What the Discord bot reads and writes: parked jobs of every profile, and the answers you give for one job."""

import json

from sqlalchemy import select

from config.settings import DB_PATH
from db.engine import session_scope
from db.models import Application, Job, JobScore, Profile, utcnow
from db.query_helpers import json_dict, json_list


def parked(app_id: int | None = None, db_path=DB_PATH) -> list[dict]:
    """Every parked job, oldest first, whichever profile it belongs to. app_id: just that one, whatever its status is."""
    with session_scope(db_path) as s:
        q = (select(Job, Application, Profile.name, JobScore.match_score).join(Application, Application.job_id == Job.id)
             .join(Profile, Profile.id == Application.profile_id)
             .outerjoin(JobScore, (JobScore.job_id == Job.id) & (JobScore.profile_id == Application.profile_id))
             .order_by(Application.parked_at, Application.id))
        q = q.where(Application.id == app_id) if app_id is not None else q.where(Application.status == "parked")
        return [dict(id=a.id, status=a.status, profile=profile, title=j.title, company=j.company, job_url=j.job_url,
                     link=a.apply_url or j.apply_url or j.job_url, score=score or 0.0, reason=a.park_reason or "", detail=a.park_detail or "",
                     tries=a.park_tries or 0, questions=json_list(a.park_questions), given=json_dict(a.given_answers), updated_at=a.updated_at)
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
