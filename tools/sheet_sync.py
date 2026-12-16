"""Keep applications.xlsx (or .csv) and the database in step: status and notes, both ways.

A status you type in the sheet is saved in the database (and in tracking and applications). What the program does
(applying, the availability check, tools.track) is written into the sheet. The changed_by column says which of the
two made the latest change: "sheet" (you) or "program". Every change is kept in the status_history table.

If you AND the program changed the same job since the last sync, nothing is overwritten: it is flagged, and
--resolve shows both sides so you can choose.

Run:  python -m tools.sheet_sync --profile NAME             sync now
      python -m tools.sheet_sync --profile NAME --dry-run   only show what would change
      python -m tools.sheet_sync --profile NAME --resolve   compare and choose where you and the program disagree

find.py and apply.py run the same sync by themselves (STATUS_SYNC_AUTO in config/settings.py).
"""

import argparse

from sheet import auto_sync, conflict_prompts, file_io, sync_report
from console.lines import tag
from db.profile_cli import add_profile_arguments, select_profile_from_args


def main() -> None:
    p = argparse.ArgumentParser(description="Sync the status and notes columns with the database.")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="show what would change and write nothing")
    mode.add_argument("--resolve", action="store_true", help="go through the conflicts and choose the winner for each")
    add_profile_arguments(p)
    args = p.parse_args()
    select_profile_from_args(args)

    if not file_io.sheet_enabled():
        raise SystemExit("CSV_LOG is off in config/settings.py, so there is no list to sync.")
    path = file_io.sheet_path()
    if not file_io.sheet_exists():
        raise SystemExit(f"No list yet at {path}. Run find.py first.")
    tag("SYNC", f"{path}")

    if args.resolve:
        conflict_prompts.resolve()
        return
    result = auto_sync.sync_sheet(dry_run=args.dry_run)
    if result is not None:
        sync_report.print_changes(result)


if __name__ == "__main__":
    main()
