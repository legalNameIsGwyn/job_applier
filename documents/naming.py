"""File and folder names for documents, from your resume.json name, the job and the templates in config/settings.py."""

import hashlib
import re
from datetime import date
from pathlib import Path

from config.settings import APPLICATION_FOLDER, APPLICATIONS_DIR
from scoring.resume_loader import load_resume

OUTPUT_DIR = Path(APPLICATIONS_DIR)


def _slug(text: str, limit: int = 30) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:limit] or "job"


def _safe(text: str) -> str:
    """Keep letters (any language), digits, '-', '_' and '.'; everything else becomes '_'."""
    return re.sub(r"[^\w.-]+", "_", text).strip("._") or "file"


def name_fields(resume: dict, job: dict | None = None) -> dict:
    """Values available to the file-name templates in config/settings.py."""
    words = resume["name"].split() or ["resume"]
    fields = {
        "name": _safe("_".join(words)),
        "first": _safe(words[0]),
        "last": _safe(words[-1]),
        "date": date.today().isoformat(),
    }
    if job:
        fields.update(
            company=_slug(job["company"]),
            title=_slug(job["title"]),
            hash=hashlib.md5((job.get("job_url") or job["title"]).encode()).hexdigest()[:6],
        )
    return fields


def render_name(template: str, fields: dict) -> str:
    """Fill a file-name template; a clear error if it uses a placeholder that doesn't exist."""
    try:
        return _safe(template.format(**fields))
    except KeyError as e:
        raise ValueError(
            f"Unknown placeholder {e} in a file-name template in config/settings.py. "
            f"Available: {', '.join('{' + k + '}' for k in fields)}"
        ) from None


def job_folder(job: dict, out_root: Path = OUTPUT_DIR) -> Path:
    return Path(out_root) / render_name(APPLICATION_FOLDER, name_fields(load_resume(), job))
