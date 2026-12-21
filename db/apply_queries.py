"""Reading what to apply to next, what is parked and what was already done."""

from collections.abc import Callable

from sqlalchemy import func, or_, select

from config.settings import DB_PATH
from db.active_profile import current_profile_id
from db.engine import session_scope
from db.models import Application, Job, JobScore
from db.query_helpers import days_ago, json_dict, json_list, on_score, status_handled
from db.sign_in_sites import blocked_in, known_in, site


def application_statuses(statuses=("applied", "closed"), db_path: str = DB_PATH) -> dict[str, str]:
    """{job_url: status} for jobs with an applications row in one of these statuses."""
    with session_scope(db_path) as s:
        rows = s.execute(select(Job.job_url, Application.status).join(Application, Application.job_id == Job.id)
                         .where(Application.status.in_(statuses), Job.job_url.is_not(None))).all()
        return {url: status for url, status in rows}


def applied_urls(db_path: str = DB_PATH) -> set[str]:
    """job_urls the bot already applied to or found closed: no documents are needed for these."""
    return set(application_statuses(db_path=db_path))


def get_candidates(min_score: float, days: float, sheet_handled: Callable[[], set[str]], include_opened: bool = False,
                   url: str | None = None, db_path: str = DB_PATH) -> list[dict]:
    """Scored jobs worth applying to that you haven't dealt with yet, best first.
    sheet_handled gives the jobs that already have a status in the applications sheet (sheet.job_rows.handled_urls)."""
    with session_scope(db_path) as s:
        pid = current_profile_id(s)
        q = (select(Job, JobScore.match_score, JobScore.search_location, Application.given_answers).outerjoin(JobScore, on_score(pid))
             .outerjoin(Application, Application.job_id == Job.id).where(Job.job_url.is_not(None)))
        if url:
            q = q.where(Job.job_url == url)
        else:
            fresh = Application.status.is_(None)
            q = q.where(JobScore.status == "scored", JobScore.match_score >= min_score,
                        JobScore.scored_at >= days_ago(days), Job.is_duplicate.is_(False),
                        or_(fresh, Application.status.in_(("opened", "filled"))) if include_opened else fresh)
            q = q.order_by(JobScore.match_score.desc())
        rows = [dict(title=j.title, company=j.company, location=j.location, job_url=j.job_url,
                     description=j.description, salary=j.salary, match_score=score or 0.0, apply_url=j.apply_url, site=j.site, sign_in=bool(j.sign_in), by_hand=bool(j.by_hand),
                     search_location=place or "", given=json_dict(given))
                for j, score, place, given in s.execute(q).all()]        
        if url:
            return rows    # you named this job yourself with --url, so no skipping
        handled = sheet_handled() | status_handled(s)
        return [r for r in rows if r["job_url"] not in handled]


def application_counts(db_path: str = DB_PATH) -> dict:
    """How many of the active profile's applications are in each status."""
    with session_scope(db_path) as s:
        q = (select(Application.status, func.count()).where(Application.profile_id == current_profile_id(s))
             .group_by(Application.status))
        return {st: n for st, n in s.execute(q).all()}


def parked_jobs(url: str | None = None, db_path: str = DB_PATH) -> list[dict]:
    """The active profile's parked list, oldest first: what needs you, and why. url limits it to one job."""
    with session_scope(db_path) as s:
        pid = current_profile_id(s)
        q = (select(Job, Application, JobScore.match_score, JobScore.search_location).join(Application, Application.job_id == Job.id)
             .outerjoin(JobScore, on_score(pid))
             .where(Application.status == "parked", Application.profile_id == pid)
             .order_by(Application.parked_at, Application.id))
        if url:
            q = q.where(Job.job_url == url)
        sites, walls = known_in(s), blocked_in(s)
        return [dict(title=j.title, company=j.company, location=j.location, job_url=j.job_url,
                     description=j.description, salary=j.salary, apply_url=a.apply_url or j.apply_url, ats=a.ats,
                     match_score=score or 0.0, reason=a.park_reason or "", detail=a.park_detail or "", questions=json_list(a.park_questions), given=json_dict(a.given_answers),
                     tries=a.park_tries or 0, parked_at=a.parked_at, search_location=place or "",
                     sign_in=bool(j.sign_in) or site(a.apply_url or j.apply_url) in sites, by_hand=bool(j.by_hand),
                     bot_site=site(a.apply_url or j.apply_url) in walls)
                for j, a, score, place in s.execute(q).all()]


def unfinished_applications(limit: int = 10, db_path: str = DB_PATH) -> list[dict]:
    """The active profile's applications that were opened or filled but not finished, newest first."""
    with session_scope(db_path) as s:
        q = (select(Job.title, Job.company, Job.job_url).join(Application, Application.job_id == Job.id)
             .where(Application.status.in_(("opened", "filled")), Application.profile_id == current_profile_id(s))
             .order_by(Application.updated_at.desc()).limit(limit))
        return [dict(title=t, company=c, job_url=u) for t, c, u in s.execute(q).all()]
