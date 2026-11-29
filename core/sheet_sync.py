"""Syncs the active profile's sheet (core/csv_log.py) with the database (core/status_sync.py).

    auto_sync()      called during main.py and apply_jobs.py runs; never raises, prints one line, off with STATUS_SYNC_AUTO = False
    sync_sheet()     the same without the safety net (used by  python -m tools.csv_sync)
    resolve()        asks, job by job, who wins where you and the program both changed a status
    count_conflicts  how many jobs are waiting for that (shown in the summary)

A conflict is never settled by itself: nothing is overwritten until you choose (python -m tools.csv_sync --resolve).
The database is imported inside the functions, so this file can be read and tested without it.
"""

import config.settings as _settings
from core import csv_log
from core import status_rules as R
from core.console import tag

RESOLVE_COMMAND = "python -m tools.csv_sync --resolve"


def auto_enabled() -> bool:
    return csv_log.enabled() and bool(getattr(_settings, "STATUS_SYNC_AUTO", True))


def _profile_id() -> int:
    from db.session import current_profile_id, session_scope
    with session_scope() as s:
        return current_profile_id(s)


def sync_sheet(dry_run: bool = False, quiet: bool = False):
    """Compare the sheet with the database and bring them in step. Returns the Result, or None if there is nothing to sync
    (no sheet yet, CSV_LOG off, or the file couldn't be read)."""
    from core import status_sync
    if not csv_log.enabled() or not csv_log.log_exists():
        return None
    rows = csv_log.read_rows()
    if rows is None:
        return None
    result = status_sync.sync(rows, _profile_id(), write_sheet=csv_log.write_cells, dry_run=dry_run)
    report(result, quiet)
    return result


def auto_sync():
    """The sync that runs inside main.py and apply_jobs.py. A problem here is reported and never stops a run."""
    if not auto_enabled():
        return None
    try:
        return sync_sheet(quiet=True)
    except Exception as e:
        tag("SYNC", f"Status sync skipped: {e}", "warn")
        return None


def count_conflicts() -> int:
    """How many jobs are waiting for your choice. Changes nothing."""
    from core import status_sync
    if not csv_log.enabled() or not csv_log.log_exists():
        return 0
    rows = csv_log.read_rows()
    return len(status_sync.make_plan(rows, _profile_id()).conflicts) if rows else 0


# --------------------------------------------------------------------------------------- what to print

def report(result, quiet: bool = False) -> None:
    """One line about what the sync did (nothing at all when quiet and nothing changed). Conflicts are always mentioned."""
    plan = result.plan
    from_sheet = sum(1 for d in plan.decisions if R.TO_DB in (d.status_action, d.notes_action))
    from_program = sum(1 for d in plan.decisions if d.program_change)
    written = len(result.sheet_writes)
    parts = []
    if from_sheet:
        parts.append(f"{from_sheet} change(s) from the sheet")
    if from_program:
        parts.append(f"{from_program} from the program")
    if written:
        parts.append(f"{written} sheet row(s) updated")
    if parts:
        tag("SYNC", ("Would sync: " if result.dry_run else "Status sync: ") + ", ".join(parts) + ".")
    elif not quiet and not plan.conflicts:
        tag("SYNC", "The sheet and the database already match.")
    if written and not result.dry_run and not result.wrote_sheet:
        tag("SYNC", "The sheet could not be updated (see above). Those rows are tried again on the next sync.", "warn")
    if plan.conflicts:
        tag("SYNC", f"{len(plan.conflicts)} job(s) where you and the program both changed the status. "
                    f"Nothing was overwritten. Compare and choose with:  {RESOLVE_COMMAND}", "warn")


def print_changes(result, show=print, limit: int = 40) -> None:
    """One line per job that changes (or would), for the command."""
    lines = []
    for d in result.plan.decisions:
        if d.conflict:
            what, word = "CONFLICT", f"sheet {_quote(d.sheet_status)} / database {_quote(d.db_status)}"
        elif d.status_action == R.TO_DB:
            what, word = "to database", _quote(d.status)
        elif d.status_action == R.TO_SHEET or d.program_change:
            what, word = ("to sheet" if d.status_action == R.TO_SHEET else "program"), _quote(d.status)
        elif d.notes_action in (R.TO_DB, R.TO_SHEET):
            what, word = ("notes to database" if d.notes_action == R.TO_DB else "notes to sheet"), ""
        elif d.changes_anything:
            what, word = "tidied", _quote(d.status)
        else:
            continue
        lines.append(f"  {what:<17} {word:<30} {d.url}")
    for line in lines[:limit]:
        show(line)
    if len(lines) > limit:
        show(f"  ...and {len(lines) - limit} more")


def _quote(text) -> str:
    return f'"{text}"' if text else "(blank)"


def _who(d) -> str:
    by = d.db_changed_by or "unknown"
    return f"{by}, {d.db_changed_at:%Y-%m-%d}" if d.db_changed_at else by


# ---------------------------------------------------------------------------------------- conflicts

def ask_conflicts(plan, rows: list[dict], ask=input, show=print) -> dict[str, str]:
    """Show each conflict side by side and ask. Returns {job_url: "sheet" or "database"} for the ones you chose.

    s = keep the sheet's value · d = keep the database's value · k = decide later · q = stop asking.
    """
    by_url = {R.clean(r.get("job_url")): r for r in rows}
    conflicts = plan.conflicts
    choices: dict[str, str] = {}
    show(f"{len(conflicts)} job(s) where the sheet and the database disagree.")
    show("'program' = apply_jobs, the availability check or tools.track. 'sheet' = typed by you in a sheet.")
    show("The sheet's change time is when a sync first saw it (Excel doesn't record when you typed).")
    show("Don't edit the sheet while you choose.")
    for n, d in enumerate(conflicts, start=1):
        row = by_url.get(d.url, {})
        title = " - ".join(x for x in (R.clean(row.get("title")), R.clean(row.get("company"))) if x) or d.url
        show()
        show(f"[{n}/{len(conflicts)}] {title}")
        show(f"    {d.url}")
        if d.status_action == R.CONFLICT:
            show(f"    status   sheet: {_quote(d.sheet_status)}   database: {_quote(d.db_status)} ({_who(d)})"
                 f"   last agreed: {_quote(d.last_status)}")
        if d.notes_action == R.CONFLICT:
            show(f"    notes    sheet: {_quote(d.sheet_notes)}   database: {_quote(d.db_notes)}"
                 f"   last agreed: {_quote(d.last_notes)}")
        while True:
            try:
                answer = ask("    s = keep the sheet's   d = keep the database's   k = decide later   q = stop: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                answer = "q"
            if answer in ("s", "d", "k", "q"):
                break
        if answer == "q":
            break
        if answer in ("s", "d"):
            choices[d.url] = "sheet" if answer == "s" else "database"
    return choices


def resolve(ask=input, show=print):
    """python -m tools.csv_sync --resolve: compare and choose, then write the result. Returns the Result, or None."""
    from core import status_sync
    rows = csv_log.read_rows()
    if rows is None:
        return None
    plan = status_sync.make_plan(rows, _profile_id())
    if not plan.conflicts:
        tag("SYNC", "No conflicts to resolve. Running a normal sync.")
        return sync_sheet()
    choices = ask_conflicts(plan, rows, ask, show)
    if not choices:
        tag("SYNC", "Nothing chosen. The conflicts stay flagged.")
        return None
    result = status_sync.settle(plan, choices, write_sheet=csv_log.write_cells)
    report(result)
    return result
