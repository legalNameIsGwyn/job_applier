"""The applications sheet as a file: where it is, and reading and writing it (applications.xlsx or applications.csv).

It sits next to the applications folder (profiles/<name>/applications.xlsx), one row per job. Every write re-sorts the
whole list (see sort_rows): newest date first, then jobs without a status, then highest score, then highest
compat_pct. Sorting by hand in Excel is therefore undone the next time the list is written.
Turn it off with CSV_LOG = False in config/settings.py. CSV_FORMAT = "xlsx" (default) or "csv" picks the file type.

If CSV_FORMAT is "xlsx" and there is no applications.xlsx yet but an applications.csv is beside it, the CSV's rows are
imported the first time the list is written. The CSV itself is left untouched.

With the .xlsx format the status column gets a dropdown of STATUS_WORDS (config/settings.py); a word that isn't on the
list is allowed but becomes "other". What the program does with the rows is in sheet/job_rows.py.
"""

import csv
import zipfile
from pathlib import Path

import config.settings as _settings
from views import ui

COLUMNS = ["job_url", "score", "compat_pct", "title",  "folder", "status", "changed_by", "notes", "company", "location", "mode", "date", "last_checked"]
SYNC_COLUMNS = ("status", "changed_by", "notes")   # the cells sheet/auto_sync.py may write
NUMERIC_COLUMNS = ("score", "compat_pct")
FORMATS = ("xlsx", "csv")
MAX_LINK_LENGTH = 2000          # Excel refuses links much longer than this
_STAMP_PREFIX = "project folder: "   # saved in the .xlsx so a moved project can be noticed

# What reading the file can raise. If it does, nothing is written back, so a damaged file is never overwritten.
_READ_ERRORS = (OSError, csv.Error, UnicodeDecodeError, zipfile.BadZipFile, KeyError, ValueError)
_announced: set[str] = set()   # messages already printed this run, so they aren't repeated


def _once(key: str, message: str) -> None:
    if key not in _announced:
        _announced.add(key)
        ui.tag("CSV", message)


def sheet_enabled() -> bool:
    return bool(getattr(_settings, "CSV_LOG", True))


def sheet_format() -> str:
    """"xlsx" or "csv" from CSV_FORMAT in settings (default xlsx). The old name LOG_FORMAT is still read when
    CSV_FORMAT is missing. Anything else falls back to xlsx."""
    fmt = str(getattr(_settings, "CSV_FORMAT", None) or getattr(_settings, "LOG_FORMAT", "xlsx")).strip().lower()
    if fmt not in FORMATS:
        _once("badformat", f'CSV_FORMAT = "{fmt}" is not "xlsx" or "csv"; using "xlsx".')
        return "xlsx"
    return fmt


def sheet_path() -> Path:
    """CSV_LOG_PATH in settings if set (its extension follows CSV_FORMAT), otherwise applications.<format>
    beside the applications folder."""
    suffix = "." + sheet_format()
    custom = getattr(_settings, "CSV_LOG_PATH", None)
    if custom:
        return Path(custom).with_suffix(suffix)
    return Path(_settings.APPLICATIONS_DIR).parent / f"applications{suffix}"


def _legacy_csv(path: Path) -> Path | None:
    """The old applications.csv to import from: only when `path` is an .xlsx that doesn't exist yet."""
    if path.suffix.lower() != ".xlsx" or path.exists():
        return None
    old = path.with_suffix(".csv")
    return old if old.exists() else None


def sheet_exists(path: Path | None = None) -> bool:
    """True if the list exists (or an old CSV is waiting to be imported into it)."""
    path = path or sheet_path()
    return path.exists() or _legacy_csv(path) is not None


def cell_text(value) -> str:
    return "" if value is None else str(value).strip()


def _number(value):
    """A float if the value is a number or numeric text, otherwise the value unchanged ("" and None stay blank)."""
    if value is None or value == "":
        return ""
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except ValueError:
        return value


def _read_csv(path: Path) -> tuple[list[str], list[dict]]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), [dict(r) for r in reader]


def _stamp() -> str:
    """Where the project is right now: the folder the generated documents live in."""
    return str(Path(_settings.APPLICATIONS_DIR).absolute())


def _read_xlsx(path: Path) -> tuple[list[str], list[dict], str]:
    """(column names, rows, the project folder this file's links were written for; "" if unknown)."""
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        stamp = cell_text(wb.properties.description)
        stamp = stamp[len(_STAMP_PREFIX):] if stamp.startswith(_STAMP_PREFIX) else ""
        lines = wb.worksheets[0].iter_rows(values_only=True)
        header = next(lines, None)
        if not header:
            return [], [], stamp
        names = [cell_text(h) for h in header]
        rows = []
        for values in lines:
            if all(v is None or v == "" for v in values):
                continue
            rows.append({n: v for n, v in zip(names, values) if n})
        return [n for n in names if n], rows, stamp
    finally:
        wb.close()   # lets go of the file so it can be replaced afterwards


def _load(path: Path) -> tuple[list[str], list[dict]]:
    """(column names, rows) from the list. Empty if there is no file yet. Raises _READ_ERRORS if it can't be read."""
    legacy = _legacy_csv(path)
    if legacy is not None:
        _once("import", f"Importing {legacy.name} into {path.name} ({legacy.name} is left as it is).")
        fields, rows = _read_csv(legacy)
        fields = COLUMNS + [f for f in fields if f not in COLUMNS]   # the old file may use another column order
        save_rows(path, fields, rows, "it is created on the next run")   # create the .xlsx now, once
        return fields, rows
    if not path.exists():
        return [], []
    if path.suffix.lower() != ".xlsx":
        return _read_csv(path)
    fields, rows, stamp = _read_xlsx(path)
    if rows and stamp != _stamp() and "refresh_failed" not in _announced:
        # The project was moved (or this sheet has no links yet): write it again so every link points at the right place.
        _once("refresh", f"Refreshing the links in {path.name} for the project's current location.")
        if not save_rows(path, all_columns(fields), rows, "the links are refreshed on the next run"):
            _announced.add("refresh_failed")   # don't try (and complain) again on every read this run
    return fields, rows


def all_columns(fields: list[str]) -> list[str]:
    """The file's own columns in their order, plus any of ours it doesn't have yet at the end."""
    fields = list(fields)
    return fields + [c for c in COLUMNS if c not in fields]


def _write_xlsx(path: Path, fields: list[str], rows: list[dict]) -> None:
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    wb = Workbook()
    wb.properties.description = _STAMP_PREFIX + _stamp()
    ws = wb.active
    ws.title = "Applications"
    ws.append(fields)
    for r, row in enumerate(rows, start=2):
        for c, field in enumerate(fields, start=1):
            value = row.get(field)
            if field in NUMERIC_COLUMNS:
                value = _number(value)
            if value is None or value == "":
                continue
            if isinstance(value, str):
                value = ILLEGAL_CHARACTERS_RE.sub("", value)
            cell = ws.cell(row=r, column=c, value=value)
            if isinstance(value, str):
                cell.data_type = "s"    # text stays text, even if it starts with "="
                target = _link_target(field, value)
                if target:
                    cell.hyperlink = target   # the cell's text is unchanged; only the link is added
                    cell.style = "Hyperlink"
    _add_status_dropdown(ws, fields, len(rows))
    wb.save(path)


def _add_status_dropdown(ws, fields: list[str], row_count: int) -> None:
    """A dropdown of the allowed status words on the status column. A word that isn't on the list is only warned
    about, not refused: it is saved as "other" and what you typed moves to the notes column."""
    if "status" not in fields:
        return
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    from sheet.status_rules import status_words
    formula = '"' + ",".join(status_words()) + '"'
    if len(formula) > 255:      # Excel's limit for a typed-in list
        return
    letter = get_column_letter(fields.index("status") + 1)
    check = DataValidation(type="list", formula1=formula, allow_blank=True, showErrorMessage=True,
                           errorStyle="warning", errorTitle="Status",
                           error="That word isn't on the list. It will be saved as 'other' and what you typed moves to notes.")
    check.add(f"{letter}2:{letter}{row_count + 201}")      # room for rows you add by hand
    ws.add_data_validation(check)


def _link_target(field: str, value: str) -> str | None:
    """Where a cell should link to: the posting for job_url, the application's folder for folder."""
    value = value.strip()
    if field == "job_url" and value.lower().startswith(("http://", "https://")):
        target = value
    elif field == "folder" and value:
        target = (Path(_settings.APPLICATIONS_DIR) / value).absolute().as_uri()
    else:
        return None
    return target if len(target) <= MAX_LINK_LENGTH else None


def _write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            out = {k: (f"{v:g}" if isinstance(v, float) else v) for k, v in row.items()}
            for field in NUMERIC_COLUMNS:
                value = _number(out.get(field))
                out[field] = f"{value:g}" if isinstance(value, float) else value
            writer.writerow(out)


def sort_rows(rows: list[dict]) -> list[dict]:
    """Newest date group first. Inside a date: jobs with no status before jobs with one, then the highest score,
    then the highest compat_pct. Rows that tie keep the order they already had."""
    def number(row, field):
        value = _number(row.get(field))
        return value if isinstance(value, float) else -1.0   # a blank or unreadable score sorts last
    rows = list(rows)
    rows.sort(key=lambda r: number(r, "compat_pct"), reverse=True)
    rows.sort(key=lambda r: number(r, "score"), reverse=True)
    rows.sort(key=lambda r: bool(cell_text(r.get("status"))))      # False (no status yet) comes first
    rows.sort(key=lambda r: cell_text(r.get("date"))[:10], reverse=True)
    return rows


def save_rows(path: Path, fields: list[str], rows: list[dict], retry_note: str) -> bool:
    """Sort the list, write it to a temporary file, then swap it in. False (with a message) if that can't be done."""
    rows = sort_rows(rows)
    tmp = path.with_name(f"{path.stem}.tmp{path.suffix}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        (_write_xlsx if path.suffix.lower() == ".xlsx" else _write_csv)(tmp, fields, rows)
        tmp.replace(path)
    except PermissionError:
        tmp.unlink(missing_ok=True)
        ui.tag("CSV", f"Could not write {path.name}. Is it open in Excel? Close it; {retry_note}.")
        return False
    except OSError as e:
        tmp.unlink(missing_ok=True)
        ui.tag("CSV", f"Could not write {path.name}: {e}")
        return False
    return True


def load_rows(path: Path):
    """_load, or None (with a message) if the file can't be read."""
    try:
        return _load(path)
    except _READ_ERRORS as e:
        ui.tag("CSV", f"Could not read {path.name} ({e}); leaving it alone.")
        return None
