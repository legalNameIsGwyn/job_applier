"""Where you and the program both changed a status: shows both, job by job, and asks who wins."""

import sheet.status_rules as R
from sheet import job_rows
from sheet.auto_sync import active_profile_id, sync_sheet
from sheet.sync_report import quote, report
from views import ui


def _who(d) -> str:
    by = d.db_changed_by or "unknown"
    return f"{by}, {d.db_changed_at:%Y-%m-%d}" if d.db_changed_at else by


def ask_conflicts(plan, rows: list[dict], ask=ui.ask, show=ui.show) -> dict[str, str]:
    """Show each conflict side by side and ask. Returns {job_url: "sheet" or "database"} for the ones you chose.

    s = keep the sheet's value · d = keep the database's value · k = decide later · q = stop asking.
    """
    by_url = {R.clean(r.get("job_url")): r for r in rows}
    conflicts = plan.conflicts
    choices: dict[str, str] = {}
    show(f"{len(conflicts)} job(s) where the sheet and the database disagree.")
    show("'program' = apply.py, the availability check or tools.track. 'sheet' = typed by you in a sheet.")
    show("The sheet's change time is when a sync first saw it (Excel doesn't record when you typed).")
    show("Don't edit the sheet while you choose.")
    for n, d in enumerate(conflicts, start=1):
        row = by_url.get(d.url, {})
        title = " - ".join(x for x in (R.clean(row.get("title")), R.clean(row.get("company"))) if x) or d.url
        show()
        show(f"[{n}/{len(conflicts)}] {title}")
        show(f"    {d.url}")
        if d.status_action == R.CONFLICT:
            show(f"    status   sheet: {quote(d.sheet_status)}   database: {quote(d.db_status)} ({_who(d)})"
                 f"   last agreed: {quote(d.last_status)}")
        if d.notes_action == R.CONFLICT:
            show(f"    notes    sheet: {quote(d.sheet_notes)}   database: {quote(d.db_notes)}"
                 f"   last agreed: {quote(d.last_notes)}")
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


def resolve(ask=ui.ask, show=ui.show):
    """python -m tools.sheet_sync --resolve: compare and choose, then write the result. Returns the Result, or None."""
    from sheet import db_sync
    rows = job_rows.read_rows()
    if rows is None:
        return None
    plan = db_sync.make_plan(rows, active_profile_id())
    if not plan.conflicts:
        ui.tag("SYNC", "No conflicts to resolve. Running a normal sync.")
        return sync_sheet()
    choices = ask_conflicts(plan, rows, ask, show)
    if not choices:
        ui.tag("SYNC", "Nothing chosen. The conflicts stay flagged.")
        return None
    result = db_sync.settle(plan, choices, write_sheet=job_rows.write_cells)
    report(result)
    return result
