"""The rows of the applications sheet: one per job, never two for the same URL.

The functions are the same for .xlsx and .csv (sheet/file_io.py), so nothing else in the project cares which one is in
use. read_rows and write_cells are the only ones the status sync (sheet/auto_sync.py) uses.
"""

from datetime import date
from pathlib import Path

from sheet.file_io import (
    all_columns, cell_text, load_rows, save_rows, sheet_enabled, sheet_exists, sheet_path, SYNC_COLUMNS,
)


def known_urls(path: Path | None = None) -> set[str]:
    """Every job_url already in the list (empty if the file is missing or CSV_LOG is off)."""
    if not sheet_enabled():
        return set()
    loaded = load_rows(path or sheet_path())
    if loaded is None:
        return set()
    return {cell_text(r.get("job_url")) for r in loaded[1]} - {""}


def _compat(job: dict):
    pct = job.get("compat_detail_pct")
    if pct is None:
        pct = job.get("compat_pct")
    return "" if pct is None else float(pct)


def add_job_row(job: dict, folder_name: str, mode: str = "", path: Path | None = None) -> bool:
    """Append one row. Returns True if a row was added, False if skipped (already there, or CSV_LOG is off)."""
    if not sheet_enabled():
        return False
    path = path or sheet_path()
    loaded = load_rows(path)
    if loaded is None:
        return False
    fields, rows = loaded
    if any(cell_text(r.get("job_url")) == job["job_url"] for r in rows):
        return False
    rows.append({
        "date": date.today().isoformat(), "title": job["title"], "company": job["company"],
        "location": job.get("location", ""),
        "score": float(job["match_score"]) if job.get("match_score") is not None else "",
        "compat_pct": _compat(job), "mode": mode, "job_url": job["job_url"], "folder": folder_name, "status": "",
    })
    return save_rows(path, all_columns(fields), rows, "the row is added on the next run")


def handled_urls(path: Path | None = None) -> set[str]:
    """job_urls whose status cell is not blank: you (or a past run) already dealt with them."""
    if not sheet_enabled():
        return set()
    loaded = load_rows(path or sheet_path())
    if loaded is None:
        return set()
    return {cell_text(r.get("job_url")) for r in loaded[1] if cell_text(r.get("status")) and cell_text(r.get("job_url"))}


def read_rows(path: Path | None = None) -> list[dict] | None:
    """Every row of the list as a dict, for the status sync. [] if there is no file or CSV_LOG is off;
    None (with a message) if the file can't be read, so nothing is synced from a damaged file."""
    path = path or sheet_path()
    if not sheet_enabled() or not sheet_exists(path):
        return []
    loaded = load_rows(path)
    return None if loaded is None else loaded[1]


def write_cells(writes: dict[str, dict], path: Path | None = None) -> bool:
    """Write the status, changed_by and notes cells for these jobs: writes maps job_url -> {"status": ..., ...}.

    Unlike update_rows this DOES replace what is in the cell: the sync has already decided that is right.
    True once the sheet holds the values (also when it already did); False if the file couldn't be read or written
    (Excel has it open?), in which case nothing was changed.
    """
    if not writes:
        return True
    path = path or sheet_path()
    if not sheet_enabled() or not sheet_exists(path):
        return False
    loaded = load_rows(path)
    if loaded is None:
        return False
    fields, rows = loaded
    changed = False
    for row in rows:
        cells = writes.get(cell_text(row.get("job_url")))
        for name, value in (cells or {}).items():
            if name in SYNC_COLUMNS and cell_text(row.get(name)) != cell_text(value):
                row[name] = value
                changed = True
    return save_rows(path, all_columns(fields), rows, "it is written on the next sync") if changed else True


def open_rows(path: Path | None = None) -> list[dict]:
    """Rows with a blank status (jobs with documents that nobody has dealt with): url, title, company, last_checked."""
    if not sheet_enabled():
        return []
    loaded = load_rows(path or sheet_path())
    if loaded is None:
        return []
    return [{"job_url": cell_text(r.get("job_url")), "title": cell_text(r.get("title")), "company": cell_text(r.get("company")),
             "last_checked": cell_text(r.get("last_checked")), "date": cell_text(r.get("date"))}
            for r in loaded[1] if cell_text(r.get("job_url")) and not cell_text(r.get("status"))]


def update_rows(updates: dict[str, dict], path: Path | None = None) -> int:
    """updates maps job_url -> {"status": "closed", "last_checked": "2026-11-20"}.

    A last_checked column is added if the file has none. A status is written only into a BLANK cell, never over
    text you wrote. Returns how many rows changed (0 if the file is missing, CSV_LOG is off or Excel has it open).
    """
    path = path or sheet_path()
    if not updates or not sheet_enabled() or not sheet_exists(path):
        return 0
    loaded = load_rows(path)
    if loaded is None:
        return 0
    fields, rows = loaded
    changed = 0
    for row in rows:
        change = updates.get(cell_text(row.get("job_url")))
        if not change:
            continue
        if change.get("last_checked"):
            row["last_checked"] = change["last_checked"]
        if change.get("status") and not cell_text(row.get("status")):
            row["status"] = change["status"]
        if change.get("clear_status") and cell_text(row.get("status")).lower() == change["clear_status"]:
            row["status"] = ""   # only text the tool wrote itself, never your own notes
        changed += 1
    if changed and not save_rows(path, all_columns(fields), rows, "run it again"):
        return 0
    return changed
