"""What the "is it still open?" check reads from and writes to the database."""

from sqlalchemy import select

from config.settings import DB_PATH
from db.models import Application, Job, Tracking, utcnow
from db.session import session_scope


def load_check_state(db_path: str = DB_PATH) -> tuple[dict, dict, set]:
    """(url -> (job id, last_checked), job id -> application status, urls you track)."""
    with session_scope(db_path) as s:
        db_jobs = {u: (i, c) for u, i, c in s.execute(select(Job.job_url, Job.id, Job.last_checked)).all() if u}
        app_status = {i: st for i, st in s.execute(select(Application.job_id, Application.status)).all()}
        tracked = set(s.scalars(select(Tracking.job_url)))
    return db_jobs, app_status, tracked


def stamp_checked(url: str, db_path: str = DB_PATH) -> None:
    """Remember that this job was checked now."""
    with session_scope(db_path) as s:
        job = s.scalar(select(Job).where(Job.job_url == url))
        if job is not None:
            job.last_checked = utcnow()


def job_and_application_status(url: str, db_path: str = DB_PATH) -> tuple[bool, str | None]:
    """(is the job in the database, the status of its application row or None)."""
    with session_scope(db_path) as s:
        job_id = s.scalar(select(Job.id).where(Job.job_url == url))
        if job_id is None:
            return False, None
        return True, s.scalar(select(Application.status).where(Application.job_id == job_id))


def delete_application(url: str, db_path: str = DB_PATH) -> None:
    """Forget the application row of a job (its closed mark, when you say it is open after all)."""
    with session_scope(db_path) as s:
        app = s.scalar(select(Application).join(Job, Application.job_id == Job.id).where(Job.job_url == url))
        if app is not None:
            s.delete(app)
