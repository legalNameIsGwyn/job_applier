"""When the latest apply.py --full-auto run started, so the Discord bot can tell its jobs from older ones (REMOTE_JOBS)."""

import json
import os
from datetime import datetime
from pathlib import Path

from config.settings import PROJECT_DIR
from db.models import utcnow
from runtime import run_log

FILE = PROJECT_DIR / "data" / "last_run.json"


def note_start(profile: str) -> None:
    """Called once by apply.py when a --full-auto run begins. A problem here must never stop the run."""
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = FILE.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"started": utcnow().isoformat(), "profile": profile}), encoding="utf-8")
        os.replace(tmp, FILE)
    except OSError as e:
        run_log.log("RUN", "start not noted", error=type(e).__name__)


def started(file: Path | None = None) -> datetime | None:
    """The start of the latest run, in the same clock as the database (UTC). None = no run was noted yet."""
    try:
        return datetime.fromisoformat(json.loads((file or FILE).read_text(encoding="utf-8"))["started"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
