"""Reading the jobs to score again."""

from sqlalchemy import func, or_, select

from config.settings import DB_PATH
from db.active_profile import current_profile_id
from db.engine import session_scope
from db.models import Job, JobScore
from db.query_helpers import on_score


def jobs_for_rescore(failed_only: bool = False, include_filtered: bool = False, url: str | None = None,
                     limit: int | None = None, include_unscored: bool = False, db_path: str = DB_PATH) -> list[dict]:
    """Jobs to score again, oldest first. include_unscored also returns jobs this profile has never seen
    (status 'new', match_score None), e.g. jobs another profile scraped. Jobs without a description are left out."""
    with session_scope(db_path) as s:
        pid = current_profile_id(s)
        q = (select(Job, JobScore).outerjoin(JobScore, on_score(pid))
             .where(Job.job_url.is_not(None), func.trim(Job.description) != "", Job.is_duplicate.is_(False)))
        if url:
            q = q.where(Job.job_url == url)
        else:
            statuses = ["scoring_failed"] if failed_only else ["scored", "scoring_failed"]
            if include_filtered and not failed_only:
                statuses.append("filtered")
            cond = JobScore.status.in_(statuses)
            if include_unscored and not failed_only:
                cond = or_(cond, JobScore.id.is_(None))
            q = q.where(cond)
        q = q.order_by(Job.id)
        if limit:
            q = q.limit(limit)
        return [dict(job_url=j.job_url, site=j.site, title=j.title, company=j.company, location=j.location,
                     description=j.description, status=sc.status if sc else "new",
                     match_score=sc.match_score if sc else None, model_score=sc.model_score if sc else None)
                for j, sc in s.execute(q).all()]
