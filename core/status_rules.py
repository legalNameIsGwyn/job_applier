"""The rules for keeping the sheet's status column and the database in step. No database, no files: just decisions.

The sheet has one `status` cell per job. The database keeps that status in `job_status` and also writes it into the
older tables (tracking.stage and applications.status). core/status_sync.py does the database work; this file decides
WHAT should happen, so the rules can be read and tested on their own.

For one job three values are compared:
    sheet     what the sheet's cell says now
    last      what the sheet said the last time the two were in step (kept in the database, per sheet)
    database  what job_status says now (after counting anything the program did since the last sync)

    only the sheet changed since `last`      -> the database takes the sheet's value   ("to_db")
    only the database changed since `last`   -> the sheet takes the database's value   ("to_sheet")
    both changed to the same value           -> nothing to do                           ("same")
    both changed to different values         -> flagged for you, nothing is overwritten ("conflict")

The notes column is compared the same way. Status words that are not on the list are turned into "other" and the
text you typed moves to notes (see normalize).
"""

from dataclasses import dataclass
from datetime import datetime

# Defaults. The same names in config/settings.py (STATUS_WORDS, STATUS_SYNONYMS) take priority.
DEFAULT_WORDS = ["applied", "screening", "interview", "offer", "rejected", "ghosted", "withdrawn",
                 "skipped", "closed", "parked", "held", "submitting", "submitted-unverified", "other"]
DEFAULT_SYNONYMS = {"auto-applied": "applied"}

OTHER = "other"
STAGE_WORDS = ("applied", "screening", "interview", "offer", "rejected", "ghosted", "withdrawn")   # tracking.stage
ADVANCED_STAGES = STAGE_WORDS[1:]                                  # everything after "applied"
APPLICATION_ONLY = ("skipped", "closed", "parked", "held", "submitting", "submitted-unverified")   # applications.status words with no tracking stage
SAME, TO_DB, TO_SHEET, CONFLICT = "same", "to_db", "to_sheet", "conflict"


def _setting(name: str, default):
    try:
        import config.settings as settings
    except SystemExit:              # no profile loaded (a bare test); use the default
        return default
    return getattr(settings, name, default)


def status_words() -> list[str]:
    return [w.strip().lower() for w in _setting("STATUS_WORDS", DEFAULT_WORDS)]


def synonyms() -> dict[str, str]:
    return {k.strip().lower(): v.strip().lower() for k, v in _setting("STATUS_SYNONYMS", DEFAULT_SYNONYMS).items()}


def clean(value) -> str:
    return "" if value is None else str(value).strip()


def normalize(raw_status, raw_notes, words=None, syn=None) -> tuple[str, str]:
    """(status word, notes) for what the sheet's two cells contain.

    A blank stays blank. A word on the list is lower-cased. A synonym (e.g. "auto-applied") becomes its word.
    Anything else becomes "other" and the text you typed is added to the notes, so nothing you wrote is lost.
    """
    words = words if words is not None else status_words()
    syn = syn if syn is not None else synonyms()
    text, notes = clean(raw_status), clean(raw_notes)
    if not text:
        return "", notes
    low = text.lower()
    if low in words:
        return low, notes
    if low in syn:
        return syn[low], notes
    if text.lower() not in notes.lower():
        notes = f"{notes} | {text}" if notes else text
    return OTHER, notes


def three_way(sheet: str, last: str, database: str) -> str:
    """Which way a value must travel (same / to_db / to_sheet / conflict). All three are plain text, "" = blank."""
    if sheet == database:
        return SAME
    sheet_changed, database_changed = sheet != last, database != last
    if sheet_changed and not database_changed:
        return TO_DB
    if database_changed and not sheet_changed:
        return TO_SHEET
    return CONFLICT      # both moved away from `last`, to different places


def derive_word(stage, stage_date, app_status, app_when):
    """The one status word the older tables imply for a job: (word, when) or (None, None).

    tracking.stage wins when it is past "applied"; then a skipped / closed / parked application; then "applied".
    `opened` (a form was opened but not finished) says nothing, so it gives (None, None) and the sheet stays blank.
    `stage_date` is tracking.updated_on (a YYYY-MM-DD text), `app_when` is applications.updated_at.
    """
    def day(text):
        try:
            return datetime.fromisoformat(str(text)) if text else None
        except ValueError:
            return None

    if stage in ADVANCED_STAGES:
        return stage, day(stage_date)
    if app_status in APPLICATION_ONLY:
        return app_status, app_when
    if stage == "applied":
        return "applied", day(stage_date)
    if app_status == "applied":
        return "applied", app_when
    return None, None


def table_targets(word: str) -> tuple[str | None, str | None]:
    """(tracking.stage, applications.status) to write for a sheet word. None = leave that table alone.

    "other" and a blank cell touch neither table: they are only remembered in job_status.
    """
    stage = word if word in STAGE_WORDS else None
    application = "applied" if word in STAGE_WORDS else (word if word in APPLICATION_ONLY else None)
    return stage, application


@dataclass
class Decision:
    """What to do for one job in one sheet."""
    url: str
    status_action: str = SAME
    notes_action: str = SAME
    status: str | None = None          # the value both sides hold afterwards (None while it is a conflict)
    notes: str | None = None
    sheet_status: str = ""             # the sheet's value, cleaned
    sheet_notes: str = ""
    last_status: str = ""
    last_notes: str = ""
    db_status: str = ""                # the database's value, counting a program change not yet recorded
    db_notes: str = ""
    program_change: tuple | None = None    # (word, when) the program did since the last sync, still to be recorded
    db_changed_by: str = ""            # who made the database's value, and when (for the compare screen)
    db_changed_at: datetime | None = None
    rewrite_sheet: bool = False        # the sheet's cells must be written (to_sheet, or a cell was tidied)
    tables_word: str | None = None     # what the older tables say now (remembered after a sync)

    @property
    def conflict(self) -> bool:
        return CONFLICT in (self.status_action, self.notes_action)

    @property
    def changed_by_after(self) -> str | None:
        """Who made the status the sheet will hold: "sheet", "program", or whatever the database already says.
        None while the status is still in conflict (the cell is left as it is)."""
        if self.status is None:
            return None
        if self.status_action == TO_DB:
            return "sheet"
        return "program" if self.program_change else self.db_changed_by

    @property
    def changes_anything(self) -> bool:
        return bool(self.program_change) or self.rewrite_sheet or \
            self.status_action in (TO_DB, TO_SHEET) or self.notes_action in (TO_DB, TO_SHEET)


def decide(url: str, raw_status, raw_notes, last_status, last_notes, db_status, db_notes,
           tables_word, tables_when, tables_seen, db_changed_by="", db_changed_at=None,
           words=None, syn=None) -> Decision:
    """Everything known about one job in, one Decision out."""
    sheet_status, sheet_notes = normalize(raw_status, raw_notes, words, syn)
    last_status, last_notes = clean(last_status), clean(last_notes)
    d0, dn = clean(db_status), clean(db_notes)

    # Did the program (apply_jobs, tools.track...) change the older tables since the last sync?
    program = tables_word or ""
    program_changed = bool(program) and program != clean(tables_seen) and program != d0
    d1 = program if program_changed else d0
    changed_by, changed_at = (("program", tables_when) if program_changed else (db_changed_by, db_changed_at))

    status_action = three_way(sheet_status, last_status, d1)
    notes_action = three_way(sheet_notes, last_notes, dn)
    status = {SAME: sheet_status, TO_DB: sheet_status, TO_SHEET: d1, CONFLICT: None}[status_action]
    notes = {SAME: sheet_notes, TO_DB: sheet_notes, TO_SHEET: dn, CONFLICT: None}[notes_action]

    tidied = (clean(raw_status) != sheet_status) or (clean(raw_notes) != sheet_notes)
    return Decision(
        url=url, status_action=status_action, notes_action=notes_action, status=status, notes=notes,
        sheet_status=sheet_status, sheet_notes=sheet_notes, last_status=last_status, last_notes=last_notes,
        db_status=d1, db_notes=dn,
        program_change=(program, tables_when) if program_changed and status_action != CONFLICT else None,
        db_changed_by=changed_by, db_changed_at=changed_at,
        rewrite_sheet=tidied or TO_SHEET in (status_action, notes_action),
        tables_word=tables_word,
    )


def override(d: Decision, choice: str) -> Decision:
    """Settle a conflict by your choice: "sheet" (the sheet's value wins) or "database" (the database's value wins)."""
    if choice not in ("sheet", "database"):
        raise ValueError('choice must be "sheet" or "database"')
    if d.status_action == CONFLICT:
        d.status_action = TO_DB if choice == "sheet" else TO_SHEET
        d.status = d.sheet_status if choice == "sheet" else d.db_status
        if choice == "database" and d.db_changed_by == "program" and d.program_change is None:
            d.program_change = (d.db_status, d.db_changed_at)   # the program's change is recorded now
    if d.notes_action == CONFLICT:
        d.notes_action = TO_DB if choice == "sheet" else TO_SHEET
        d.notes = d.sheet_notes if choice == "sheet" else d.db_notes
    d.rewrite_sheet = d.rewrite_sheet or choice == "database"
    return d


def sheet_writes(decisions) -> dict[str, dict]:
    """url -> the cells to write into the sheet ({"status", "changed_by", "notes"}); only jobs where something changes.
    A value still in conflict is left out, so the cell you typed stays as it is."""
    out = {}
    for d in decisions:
        if not d.changes_anything:
            continue
        cells = {}
        if d.status is not None:
            cells["status"] = d.status
            cells["changed_by"] = d.changed_by_after or ""
        if d.notes is not None:
            cells["notes"] = d.notes
        if cells:
            out[d.url] = cells
    return out


def final_values(decisions) -> dict[str, tuple[str, str]]:
    """url -> (status, notes) the sheet and database hold once everything is written. A value still in conflict keeps
    its old `last` value, so the conflict is found again next time."""
    return {d.url: (d.status if d.status is not None else d.last_status,
                    d.notes if d.notes is not None else d.last_notes) for d in decisions}
