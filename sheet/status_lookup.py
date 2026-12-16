"""Reading the synced status of a job and how it changed over time."""

from sqlalchemy import select

from config.settings import DB_PATH
from db.engine import session_scope
from db.models import JobStatus, StatusHistory


def sheet_status(job_url: str, db_path: str = DB_PATH) -> dict | None:
    """The synced status word for a job (what the sheet's status column holds): status, changed_by, changed_at, notes."""
    with session_scope(db_path) as s:
        js = s.scalar(select(JobStatus).where(JobStatus.job_url == job_url))
        return None if js is None else {"status": js.status, "changed_by": js.changed_by,
                                        "changed_at": js.changed_at, "notes": js.notes}


def status_history(job_url: str, db_path: str = DB_PATH) -> list[dict]:
    """Every change of the sheet status for a job, oldest first: old_status, new_status, changed_by, changed_at."""
    with session_scope(db_path) as s:
        rows = s.execute(select(StatusHistory.old_status, StatusHistory.new_status, StatusHistory.changed_by,
                                StatusHistory.changed_at).where(StatusHistory.job_url == job_url)
                         .order_by(StatusHistory.changed_at, StatusHistory.id)).all()
        return [{"old_status": o, "new_status": n, "changed_by": b, "changed_at": a} for o, n, b, a in rows]
