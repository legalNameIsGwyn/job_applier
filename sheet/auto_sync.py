"""Keeps the active profile's sheet and the database in step.

    auto_sync()      called during find.py and apply.py runs; never raises, prints one line, off with STATUS_SYNC_AUTO = False
    sync_sheet()     the same without the safety net (used by  python -m tools.sheet_sync)
    count_conflicts  how many jobs are waiting for your choice (shown in the summary)

A conflict is never settled by itself: nothing is overwritten until you choose (python -m tools.sheet_sync --resolve,
sheet/conflict_prompts.py). The database is imported inside the functions, so this file can be read and tested without it.
"""

import config.settings as _settings
from console.lines import tag
from sheet import file_io, job_rows
from sheet.sync_report import report


def auto_enabled() -> bool:
    return file_io.sheet_enabled() and bool(getattr(_settings, "STATUS_SYNC_AUTO", True))


def active_profile_id() -> int:
    from db.active_profile import current_profile_id
    from db.engine import session_scope
    with session_scope() as s:
        return current_profile_id(s)


def sync_sheet(dry_run: bool = False, quiet: bool = False):
    """Compare the sheet with the database and bring them in step. Returns the Result, or None if there is nothing to sync
    (no sheet yet, CSV_LOG off, or the file couldn't be read)."""
    from sheet import db_sync
    if not file_io.sheet_enabled() or not file_io.sheet_exists():
        return None
    rows = job_rows.read_rows()
    if rows is None:
        return None
    result = db_sync.sync(rows, active_profile_id(), write_sheet=job_rows.write_cells, dry_run=dry_run)
    report(result, quiet)
    return result


def auto_sync():
    """The sync that runs inside find.py and apply.py. A problem here is reported and never stops a run."""
    if not auto_enabled():
        return None
    try:
        return sync_sheet(quiet=True)
    except Exception as e:
        tag("SYNC", f"Status sync skipped: {e}", "warn")
        return None


def count_conflicts() -> int:
    """How many jobs are waiting for your choice. Changes nothing."""
    from sheet import db_sync
    if not file_io.sheet_enabled() or not file_io.sheet_exists():
        return 0
    rows = job_rows.read_rows()
    return len(db_sync.make_plan(rows, active_profile_id()).conflicts) if rows else 0
