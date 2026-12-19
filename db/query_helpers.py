"""Small pieces the query files share."""

import json
from datetime import datetime, timedelta

from sqlalchemy import and_, select

from db.models import Job, JobScore, JobStatus, utcnow


def days_ago(days) -> datetime:
    return utcnow() - timedelta(days=float(days))


def json_list(value) -> list:
    try:
        items = json.loads(value)
    except (TypeError, ValueError):
        return [value] if value else []
    return items if isinstance(items, list) else []


def json_dict(value) -> dict:
    try:
        found = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def on_score(pid):
    return and_(JobScore.job_id == Job.id, JobScore.profile_id == pid)


def status_handled(s) -> set[str]:
    """job_urls with a status in job_status: set in ANY profile's sheet, or by the program. Counts like a status in
    this profile's own sheet, so a job you marked in one profile's sheet isn't offered again in another."""
    return set(s.scalars(select(JobStatus.job_url).where(JobStatus.status != "")))
