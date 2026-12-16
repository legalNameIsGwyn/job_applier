"""Reading jobs with their scores: the top and bottom lists, and one job by its link."""

from collections.abc import Callable

from sqlalchemy import exists, select

from config.settings import DB_PATH
from db.active_profile import current_profile_id
from db.engine import session_scope
from db.models import Application, Job, JobScore, JobStatus
from db.query_helpers import days_ago, json_list, on_score, status_handled

HANDLED_STATUSES = ("applied", "skipped", "closed")   # jobs in these states aren't shown as new matches


def get_jobs(n: int = 10, order: str = "top", min_score: float | None = None, max_score: float | None = None,
             days: float | None = None, include_zero: bool = True, failed_only: bool = False,
             exclude_handled: bool = False, sheet_handled: Callable[[], set[str]] | None = None,
             db_path: str = DB_PATH) -> list[dict]:
    """Top or bottom N jobs the active profile scored. Duplicates are left out.

    exclude_handled also leaves out jobs you applied to, skipped or found closed, and jobs with a status in
    job_status or in the sheet (sheet_handled is sheet.job_rows.handled_urls, called only when it is needed).
    """
    if order not in ("top", "bottom"):
        raise ValueError("order must be 'top' or 'bottom'")
    with session_scope(db_path) as s:
        q = (select(Job, JobScore).join(JobScore, JobScore.job_id == Job.id)
             .where(JobScore.profile_id == current_profile_id(s), Job.is_duplicate.is_(False)))
        if failed_only:
            q = q.where(JobScore.match_score < 0)
        else:
            q = q.where(JobScore.match_score >= 0)
            if not include_zero:
                q = q.where(JobScore.match_score > 0)
        if min_score is not None:
            q = q.where(JobScore.match_score >= min_score)
        if max_score is not None:
            q = q.where(JobScore.match_score <= max_score)
        if days is not None:
            q = q.where(JobScore.scored_at >= days_ago(days))
        col = JobScore.match_score
        q = q.order_by(col.desc() if order == "top" else col.asc(), JobScore.scored_at.desc())
        if exclude_handled:
            done = exists().where(Application.job_id == Job.id, Application.status.in_(HANDLED_STATUSES))
            q = q.where(~done)          # no .limit() yet: the CSV check below can remove more, then we cut to n
        else:
            q = q.limit(int(n))
        rows = s.execute(q).all()
        if exclude_handled:
            csv_done = (sheet_handled() if sheet_handled else set()) | status_handled(s)
            rows = [(j, sc) for j, sc in rows if j.job_url not in csv_done][:int(n)]
        return [dict(id=j.id, title=j.title, company=j.company, location=j.location, job_url=j.job_url,
                     match_score=sc.match_score, compat_pct=sc.compat_pct, compat_detail_pct=sc.compat_detail_pct,
                     compat_missing=json_list(sc.compat_missing), compat_capped=bool(sc.compat_capped),
                     matched_skills=json_list(sc.matched_skills),
                     gaps=json_list(sc.gaps), description=j.description, salary=j.salary, apply_url=j.apply_url,
                     scraped_at=str(j.scraped_at)) for j, sc in rows]


def get_job_by_url(url: str, db_path: str = DB_PATH) -> dict | None:
    with session_scope(db_path) as s:
        r = s.execute(select(Job, JobScore).outerjoin(JobScore, on_score(current_profile_id(s)))
                      .where(Job.job_url == url)).first()
        if not r:
            return None
        j, sc = r
        return dict(id=j.id, title=j.title, company=j.company, location=j.location, job_url=j.job_url,
                    description=j.description, match_score=sc.match_score if sc else None,
                    compat_pct=sc.compat_pct if sc else None, compat_detail_pct=sc.compat_detail_pct if sc else None,
                    compat_missing=json_list(sc.compat_missing) if sc else [], compat_capped=bool(sc and sc.compat_capped),
                    gaps=json_list(sc.gaps) if sc else [])


def job_state(url: str, db_path: str = DB_PATH) -> dict | None:
    """One job by its link, for tools.addjob: the job, this profile's score for it, and where it stands.

    Same keys as get_jobs, plus score_status (None when this profile never scored it), application_status (what the
    program or you did with it) and sheet_status (the status typed in the applications sheet). None if the job isn't saved."""
    with session_scope(db_path) as s:
        r = s.execute(select(Job, JobScore, Application.status, JobStatus.status)
                      .outerjoin(JobScore, on_score(current_profile_id(s)))
                      .outerjoin(Application, Application.job_id == Job.id)
                      .outerjoin(JobStatus, JobStatus.job_url == Job.job_url)
                      .where(Job.job_url == url)).first()
        if not r:
            return None
        j, sc, app_status, sheet_status = r
        return dict(id=j.id, site=j.site, title=j.title, company=j.company, location=j.location, job_url=j.job_url,
                    description=j.description, salary=j.salary, apply_url=j.apply_url, scraped_at=str(j.scraped_at),
                    is_duplicate=bool(j.is_duplicate),
                    score_status=sc.status if sc else None,
                    match_score=sc.match_score if sc else None,
                    compat_pct=sc.compat_pct if sc else None,
                    compat_detail_pct=sc.compat_detail_pct if sc else None,
                    compat_missing=json_list(sc.compat_missing) if sc else [],
                    compat_capped=bool(sc and sc.compat_capped),
                    matched_skills=json_list(sc.matched_skills) if sc else [],
                    gaps=json_list(sc.gaps) if sc else [],
                    application_status=app_status, sheet_status=sheet_status or None)
