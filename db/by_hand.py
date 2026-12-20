"""Saving what you did with a job yourself, outside the program (the Indeed helper: remote/indeed_desk.py)."""

from sqlalchemy import select

from config.settings import DB_PATH
from db.engine import session_scope
from db.models import Application, Job, Profile
from db.tracking import log_applied
from runtime.run_log import log as run_log

BY_HAND = ("applied", "skipped", "closed")


def save_by_hand(job_id: int, profile: str, status: str, ats: str, folder: str | None = None, db_path=DB_PATH) -> bool:
    """You applied to this job yourself, don't want it, or saw that it is closed. Applied also starts tracking it.
    False if the job is gone, or something was already recorded for it."""
    if status not in BY_HAND:
        raise ValueError(f"status must be one of: {', '.join(BY_HAND)}")
    with session_scope(db_path) as s:
        job, pid = s.get(Job, job_id), s.scalar(select(Profile.id).where(Profile.name == profile))
        if job is None or pid is None or s.scalar(select(Application.id).where(Application.job_id == job_id)):
            return False
        s.add(Application(job_id=job_id, profile_id=pid, apply_url=job.job_url, ats=ats, status=status, note="you said so in Discord"))
        url = job.job_url
    run_log("DB", "application by hand", job=url, status=status, ats=ats)
    if status == "applied":
        log_applied(url, ats=ats, folder=folder, db_path=db_path, profile_id=pid)
    return True


def is_open(job_id: int, db_path=DB_PATH) -> bool:
    """Is the job still there, with nothing recorded for it?"""
    with session_scope(db_path) as s:
        return s.get(Job, job_id) is not None and s.scalar(select(Application.id).where(Application.job_id == job_id)) is None


def url_of(job_id: int, db_path=DB_PATH) -> str | None:
    with session_scope(db_path) as s:
        return s.scalar(select(Job.job_url).where(Job.id == job_id))


def job_ids(urls: list[str], db_path=DB_PATH) -> dict[str, int]:
    """{job_url: id}"""
    with session_scope(db_path) as s:
        return {url: number for url, number in s.execute(select(Job.job_url, Job.id).where(Job.job_url.in_(urls))).all()}
