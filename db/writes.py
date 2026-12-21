"""Saving jobs, scores and applications. Every score is stored for the active profile (db/active_profile.py)."""

import json

from sqlalchemy import select

from config.settings import DB_PATH
from db.active_profile import active_profile_name, current_profile_id, get_or_create_profile
from db.engine import create_tables, get_engine, session_scope
from db.models import Application, Job, JobScore, utcnow
from runtime.run_log import log as run_log
from views import ui

# match_score stored when scoring failed, so failures differ from a real 0 (auto-reject).
FAILED_SCORE = -1.0


def init_db(db_path: str = DB_PATH) -> None:
    """Create any missing tables and make sure the active profile exists."""
    create_tables(get_engine(db_path))
    with session_scope(db_path) as s:
        get_or_create_profile(s, active_profile_name())
    ui.tag("DB", f"Initialized database at {db_path} (profile: {active_profile_name()})")


def get_scored_urls(db_path: str = DB_PATH) -> set[str]:
    """URLs already handled for the active profile: scored or filtered by it (failed ones are retried),
    plus any job known to be a duplicate."""
    with session_scope(db_path) as s:
        pid = current_profile_id(s)
        scored = s.scalars(
            select(Job.job_url).join(JobScore, JobScore.job_id == Job.id)
            .where(JobScore.profile_id == pid, JobScore.match_score >= 0, Job.job_url.is_not(None)))
        dupes = s.scalars(select(Job.job_url).where(Job.is_duplicate.is_(True), Job.job_url.is_not(None)))
        return set(scored) | set(dupes)


def save_job(
    job: dict,
    score: dict,
    db_path: str = DB_PATH,
    status: str | None = None,
    model_score: float | None = None,
    keyword_score: float | None = None,
    duplicate_of: str | None = None,
    compat: dict | None = None,
) -> None:
    """Insert or update one job (stored once) and the active profile's score for it.

    job:           site, job_url, title, company, location, description, apply_url, salary,
                   search_location (which of your locations found it; kept as it was when missing)
    score:         match_score (the final score), matched_skills, gaps
    status:        defaults to "scored" or "scoring_failed"; "filtered" and "duplicate" are passed in
    duplicate_of:  with status="duplicate", the job_url of the posting this copies. A duplicate is
                   flagged on the job itself and gets no score row; its real scores aren't overwritten.
    compat:        scoring.compat_model.compute(...) result: pct, detail_pct, missing, capped. Left alone when None.
    """
    failed = score["match_score"] < 0
    status = status or ("scoring_failed" if failed else "scored")
    if model_score is None and not failed and status != "duplicate":
        model_score = score["match_score"]
    url = job.get("job_url") or None

    with session_scope(db_path) as s:
        row = s.scalar(select(Job).where(Job.job_url == url)) if url else None
        if row is None:
            row = Job(site=job.get("site") or "unknown", job_url=url, title=job.get("title") or "",
                        company=job.get("company") or "", location=job.get("location") or "",
                        description=job.get("description") or "", apply_url=job.get("apply_url") or None, 
                        salary=job.get("salary") or None, found_by_profile_id=current_profile_id(s))
            s.add(row)
            s.add(row)
            s.flush()
        else:
            if job.get("description") and not row.description:   # filtered jobs were saved before the page was fetched
                row.description = job["description"]
            if job.get("apply_url"):
                row.apply_url = job["apply_url"]
            if job.get("salary"):
                row.salary = job["salary"]

        if status == "duplicate":
            row.is_duplicate = True
            if duplicate_of:
                row.duplicate_of_id = s.scalar(select(Job.id).where(Job.job_url == duplicate_of))
            return

        pid = current_profile_id(s)
        values = dict(
            status=status, match_score=float(score["match_score"]),
            model_score=None if model_score is None else float(model_score),
            keyword_score=None if keyword_score is None else float(keyword_score),
            matched_skills=json.dumps(list(score.get("matched_skills", []))),
            gaps=json.dumps(list(score.get("gaps", []))),
        )
        if job.get("search_location"):
            values["search_location"] = job["search_location"]
        if compat:
            values.update(
                compat_pct=compat.get("pct"), compat_detail_pct=compat.get("detail_pct"),
                compat_missing=json.dumps(list(compat.get("missing", []))), compat_capped=int(bool(compat.get("capped"))),
            )
        existing = s.scalar(select(JobScore).where(JobScore.job_id == row.id, JobScore.profile_id == pid))
        if existing is None:
            s.add(JobScore(job_id=row.id, profile_id=pid, **values))
        else:
            for key, value in values.items():
                setattr(existing, key, value)
            existing.is_retry = 1


def set_apply_url(job_url: str, apply_url: str, db_path: str = DB_PATH) -> bool:
    """Store the employer's own application link for a job. False if the job isn't in the database."""
    with session_scope(db_path) as s:
        row = s.scalar(select(Job).where(Job.job_url == job_url))
        if row is None:
            return False
        row.apply_url = apply_url
        run_log("DB", "apply_url", job=job_url, apply_url=apply_url)
        return True


def record_application(job_url: str, status: str, apply_url: str | None = None,
                       ats: str | None = None, note: str | None = None, db_path: str = DB_PATH) -> bool:
    """Remember what happened with a job (applied / skipped / opened / closed). False if the job isn't in the database."""
    with session_scope(db_path) as s:
        job_id = s.scalar(select(Job.id).where(Job.job_url == job_url))
        if job_id is None:
            return False
        app = s.scalar(select(Application).where(Application.job_id == job_id))
        if app is None:
            s.add(Application(job_id=job_id, profile_id=current_profile_id(s), apply_url=apply_url,
                              ats=ats, status=status, note=note))
        else:
            app.status = status
            app.apply_url = apply_url or app.apply_url
            app.ats = ats or app.ats
            app.note = note or app.note
            app.updated_at = utcnow()
        run_log("DB", "application", job=job_url, status=status, ats=ats, apply_url=apply_url, note=note)
        return True


def record_parked(job_url: str, reason: str, detail: str = "", apply_url: str | None = None,
                  ats: str | None = None, db_path: str = DB_PATH, questions: list | None = None) -> bool:
    """Put a job on the parked list: it needed you (see applying/park_reasons.py). Parking it again raises park_tries
    and keeps the time it was first parked. questions: what needed you, in full. False if the job isn't in the database."""
    with session_scope(db_path) as s:
        job_id = s.scalar(select(Job.id).where(Job.job_url == job_url))
        if job_id is None:
            return False
        if reason == "sign-in needed":   # applying.park_reasons.SIGN_IN; kept when a later try stops for another reason
            s.get(Job, job_id).sign_in = True
        if reason == "you send it yourself":   # applying.park_reasons.BY_HAND
            s.get(Job, job_id).by_hand = True
        now = utcnow()
        saved = json.dumps(questions, ensure_ascii=False) if questions else None
        app = s.scalar(select(Application).where(Application.job_id == job_id))
        if app is None:
            s.add(Application(job_id=job_id, profile_id=current_profile_id(s), apply_url=apply_url, ats=ats,
                              status="parked", park_reason=reason, park_detail=detail or None, park_questions=saved,
                              park_tries=1, parked_at=now))
        else:
            if app.status != "parked":
                app.parked_at = now          # it was handled some other way before; the clock starts now
            app.status = "parked"
            app.apply_url = apply_url or app.apply_url
            app.ats = ats or app.ats
            app.park_reason = reason
            app.park_detail = detail or None
            app.park_questions = saved
            app.park_tries = (app.park_tries or 0) + 1
            app.updated_at = now
        run_log("DB", "parked", job=job_url, reason=reason, detail=detail, ats=ats, apply_url=apply_url)
        return True


def clear_missing_link_markers(markers, db_path: str = DB_PATH) -> int:
    """Forget "no link found" results so those jobs are searched for again."""
    with session_scope(db_path) as s:
        rows = s.scalars(select(Job).where(Job.apply_url.in_(list(markers)))).all()
        for j in rows:
            j.apply_url = None
        return len(rows)


def mark_duplicates(pairs: list[tuple[int, int]], db_path: str = DB_PATH) -> None:
    """pairs: (duplicate job id, original job id). Scores are left as they were."""
    with session_scope(db_path) as s:
        for dup_id, original_id in pairs:
            job = s.get(Job, dup_id)
            job.is_duplicate, job.duplicate_of_id = True, original_id
