"""What a status sync prints: the one-line result, and the list of changes for the command."""

import sheet.status_rules as R
from views import ui

RESOLVE_COMMAND = "python -m tools.sheet_sync --resolve"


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
        ui.tag("SYNC", ("Would sync: " if result.dry_run else "Status sync: ") + ", ".join(parts) + ".")
    elif not quiet and not plan.conflicts:
        ui.tag("SYNC", "The sheet and the database already match.")
    if written and not result.dry_run and not result.wrote_sheet:
        ui.tag("SYNC", "The sheet could not be updated (see above). Those rows are tried again on the next sync.", "warn")
    if plan.conflicts:
        ui.tag("SYNC", f"{len(plan.conflicts)} job(s) where you and the program both changed the status. "
                       f"Nothing was overwritten. Compare and choose with:  {RESOLVE_COMMAND}", "warn")


def print_changes(result, show=ui.show, limit: int = 40) -> None:
    """One line per job that changes (or would), for the command."""
    lines = []
    for d in result.plan.decisions:
        if d.conflict:
            what, word = "CONFLICT", f"sheet {quote(d.sheet_status)} / database {quote(d.db_status)}"
        elif d.status_action == R.TO_DB:
            what, word = "to database", quote(d.status)
        elif d.status_action == R.TO_SHEET or d.program_change:
            what, word = ("to sheet" if d.status_action == R.TO_SHEET else "program"), quote(d.status)
        elif d.notes_action in (R.TO_DB, R.TO_SHEET):
            what, word = ("notes to database" if d.notes_action == R.TO_DB else "notes to sheet"), ""
        elif d.changes_anything:
            what, word = "tidied", quote(d.status)
        else:
            continue
        lines.append(f"  {what:<17} {word:<30} {d.url}")
    for line in lines[:limit]:
        show(line)
    if len(lines) > limit:
        show(f"  ...and {len(lines) - limit} more")


def quote(text) -> str:
    return f'"{text}"' if text else "(blank)"
