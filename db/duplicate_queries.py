"""Reading the jobs the duplicate check compares."""

from sqlalchemy import exists, func, select

from config.settings import DB_PATH
from db.engine import session_scope
from db.models import Application, Job, JobScore


def load_known(db_path: str = DB_PATH) -> list[dict]:
    """Jobs to compare new ones against: not duplicates, and scored by at least one profile."""
    with session_scope(db_path) as s:
        q = select(Job).where(Job.is_duplicate.is_(False),
                              exists().where(JobScore.job_id == Job.id, JobScore.status == "scored"))
        return [dict(job_url=j.job_url, title=j.title, company=j.company, location=j.location,
                     description=j.description) for j in s.scalars(q)]


def dedupe_candidates(db_path: str = DB_PATH) -> list[dict]:
    """Jobs for the duplicate sweep: best score across profiles, and any application status."""
    with session_scope(db_path) as s:
        q = (select(Job, func.max(JobScore.match_score), Application.status)
             .join(JobScore, JobScore.job_id == Job.id).outerjoin(Application, Application.job_id == Job.id)
             .where(JobScore.status == "scored", Job.is_duplicate.is_(False)).group_by(Job.id, Application.status))
        return [dict(id=j.id, job_url=j.job_url, title=j.title, company=j.company, location=j.location,
                     description=j.description, match_score=score, apply_url=j.apply_url, application=app)
                for j, score, app in s.execute(q).all()]
