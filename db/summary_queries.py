"""Reading the counts for the summary and the stats."""

from datetime import datetime

from sqlalchemy import func, select

from config.settings import DB_PATH
from db.active_profile import current_profile_id
from db.engine import session_scope
from db.models import Job, JobScore
from db.query_helpers import days_ago, on_score


def status_counts(days: float | None = None, db_path: str = DB_PATH) -> dict:
    """{status: count} for the active profile, with duplicates under 'duplicate'. days limits to recent jobs."""
    with session_scope(db_path) as s:
        pid = current_profile_id(s)
        q = (select(JobScore.status, func.count()).join(Job, Job.id == JobScore.job_id)
             .where(JobScore.profile_id == pid, Job.is_duplicate.is_(False)).group_by(JobScore.status))
        dq = select(func.count()).select_from(Job).where(Job.is_duplicate.is_(True))
        if days is not None:
            q = q.where(JobScore.scored_at >= days_ago(days))
            dq = dq.where(Job.scraped_at >= days_ago(days))
        out = {status: n for status, n in s.execute(q).all()}
        dupes = s.scalar(dq)
        if dupes:
            out["duplicate"] = dupes
        return out


def stats_jobs(since: str | None = None, db_path: str = DB_PATH) -> list[dict]:
    """Jobs for the stats funnel: id, site, title, company, match_score, status, scraped_at, job_url.
    since = 'YYYY-MM-DD'. Duplicates appear with status 'duplicate' and score 0."""
    cut = datetime.strptime(since, "%Y-%m-%d") if since else None
    with session_scope(db_path) as s:
        pid = current_profile_id(s)
        q = (select(Job, JobScore.status, JobScore.match_score).outerjoin(JobScore, on_score(pid)))
        if cut:
            q = q.where(Job.scraped_at >= cut)
        out = []
        for j, status, score in s.execute(q).all():
            if j.is_duplicate:
                status, score = "duplicate", 0.0
            elif status is None:
                continue   # never seen by this profile
            out.append(dict(id=j.id, site=j.site, title=j.title, company=j.company, match_score=score,
                            status=status, scraped_at=str(j.scraped_at), job_url=j.job_url))
        return out
