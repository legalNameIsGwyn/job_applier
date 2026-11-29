"""Keeps the sheet's status and notes columns and the database in step: the database half.

core/status_rules.py decides what should happen for each job; this file reads the database to feed it and writes
the result back. It never opens the sheet itself: the caller hands in the sheet's rows and (optionally) a function
that writes cells back, so the same engine serves the command and the automatic sync during runs.

    rows = [{"job_url": ..., "status": ..., "notes": ...}, ...]       what the sheet says now
    result = sync(rows, profile_id, write_sheet=my_writer)            plan, update the database, update the sheet
    result.plan.conflicts                                             jobs where you and the program disagree

The database keeps, per job: job_status (the status and notes, who changed them and when), sheet_sync (what each
profile's sheet held last time they matched), status_history (every status change). The older tables are kept
consistent too: a status you type is written into tracking.stage and applications.status (see table_targets).

Self-check on a temporary database:  python -m core.status_sync --selftest
"""

from dataclasses import dataclass, field

from sqlalchemy import select

from config.settings import DB_PATH
from core import status_rules as R
from db.models import (Application, Job, JobScore, JobStatus, SheetSync, StatusHistory, Tracking, TrackingEvent,
                       utcnow)
from db.session import session_scope
from db.tracking import today

CHUNK = 500     # SQLite limits how many values one query may take


def _chunks(items, size=CHUNK):
    for i in range(0, len(items), size):
        yield items[i:i + size]


@dataclass
class Plan:
    profile_id: int
    decisions: list = field(default_factory=list)

    @property
    def conflicts(self) -> list:
        return [d for d in self.decisions if d.conflict]

    @property
    def to_db(self) -> list:
        return [d for d in self.decisions if R.TO_DB in (d.status_action, d.notes_action)]

    @property
    def to_sheet(self) -> list:
        return [d for d in self.decisions if d.rewrite_sheet]


@dataclass
class Result:
    plan: Plan
    sheet_writes: dict
    wrote_sheet: bool           # False if the sheet could not be updated (Excel open?) or no writer was given
    dry_run: bool = False


# ------------------------------------------------------------------------------------ reading

def _tables_state(s, urls) -> dict:
    """url -> (word, when) that tracking and applications imply (see derive_word)."""
    out = {}
    for part in _chunks(urls):
        stages = {t.job_url: t for t in s.scalars(select(Tracking).where(Tracking.job_url.in_(part)))}
        apps = {url: (status, when) for url, status, when in s.execute(
            select(Job.job_url, Application.status, Application.updated_at)
            .join(Application, Application.job_id == Job.id).where(Job.job_url.in_(part)))}
        for url in part:
            t = stages.get(url)
            status, when = apps.get(url, (None, None))
            out[url] = R.derive_word(t.stage if t else None, t.updated_on if t else None, status, when)
    return out


def make_plan(rows: list[dict], profile_id: int, db_path: str = DB_PATH) -> Plan:
    """Compare the sheet's rows with the database. Changes nothing."""
    seen, wanted = set(), []
    for row in rows:
        url = R.clean(row.get("job_url"))
        if url and url not in seen:
            seen.add(url)
            wanted.append((url, row))
    urls = [u for u, _ in wanted]
    decisions = []
    with session_scope(db_path) as s:
        statuses, synced = {}, {}
        for part in _chunks(urls):
            statuses.update({j.job_url: j for j in s.scalars(select(JobStatus).where(JobStatus.job_url.in_(part)))})
            synced.update({x.job_url: x for x in s.scalars(
                select(SheetSync).where(SheetSync.job_url.in_(part), SheetSync.profile_id == profile_id))})
        tables = _tables_state(s, urls)
        for url, row in wanted:
            js, ss = statuses.get(url), synced.get(url)
            word, when = tables[url]
            decisions.append(R.decide(
                url, row.get("status"), row.get("notes"),
                ss.synced_status if ss else "", ss.synced_notes if ss else "",
                js.status if js else "", js.notes if js else "",
                word, when, js.tables_seen if js else "",
                js.changed_by if js else "", js.changed_at if js else None))
    return Plan(profile_id, decisions)


# ------------------------------------------------------------------------------------ writing

def _history(s, url, old, new, by, when, note=None):
    s.add(StatusHistory(job_url=url, old_status=old or "", new_status=new or "", changed_by=by,
                        changed_at=when, note=note))


def _map_to_tables(s, url: str, word: str, profile_id: int, now) -> None:
    """Write a status you set in the sheet into tracking.stage and applications.status (see table_targets).

    Done inside the caller's session: SQLite allows only one writer, so this must not open another one.
    A stage set for a job that wasn't tracked yet starts the tracking row at "applied" dated today.
    """
    stage, app_status = R.table_targets(word)
    if not stage and not app_status:
        return
    job = s.scalar(select(Job).where(Job.job_url == url))
    if stage:
        day = today()
        t = s.scalar(select(Tracking).where(Tracking.job_url == url))
        if t is None:
            score = (s.scalar(select(JobScore.match_score).where(JobScore.job_id == job.id,
                                                                  JobScore.profile_id == profile_id)) if job else None)
            t = Tracking(job_url=url, job_id=job.id if job else None, profile_id=profile_id, stage="applied",
                         applied_on=day, updated_on=day, site=job.site if job else None, score_at_apply=score)
            s.add(t)
            s.flush()
            s.add(TrackingEvent(tracking_id=t.id, stage="applied", on_date=day, note="set in the sheet"))
        if t.stage != stage:
            t.stage, t.updated_on = stage, day
            s.add(TrackingEvent(tracking_id=t.id, stage=stage, on_date=day, note="set in the sheet"))
    if app_status and job is not None:          # an applications row needs the job to be in the database
        app = s.scalar(select(Application).where(Application.job_id == job.id))
        if app is None:
            app = Application(job_id=job.id, profile_id=profile_id, apply_url=job.apply_url, status=app_status,
                              note="set in the sheet")
            s.add(app)
        else:
            app.status, app.updated_at = app_status, now
        if app_status == "parked" and not app.park_reason:
            app.park_reason, app.parked_at, app.park_tries = "set in the sheet", app.parked_at or now, app.park_tries or 0


def apply_plan(plan: Plan, db_path: str = DB_PATH) -> None:
    """Write the database side of every decision. A value still in conflict is not touched."""
    now = utcnow()
    with session_scope(db_path) as s:
        for d in plan.decisions:
            status_ok = d.status_action != R.CONFLICT
            js = s.scalar(select(JobStatus).where(JobStatus.job_url == d.url))
            if js is None:
                if not (d.status or d.notes or d.program_change):
                    continue                                    # nothing worth a row
                js = JobStatus(job_url=d.url, status="", changed_by="", notes="", tables_seen="")
                s.add(js)
                s.flush()
            if d.program_change and status_ok:                  # the program changed things since the last sync
                word, when = d.program_change
                _history(s, d.url, js.status, word, "program", when or now)
                js.status, js.changed_by, js.changed_at = word, "program", when or now
            if d.status_action == R.TO_DB:                      # you changed the sheet
                if d.status != js.status:
                    _history(s, d.url, js.status, d.status, "sheet", now)
                js.status, js.changed_by, js.changed_at = d.status, "sheet", now
                _map_to_tables(s, d.url, d.status, plan.profile_id, now)
                s.flush()
            if d.notes_action == R.TO_DB:
                js.notes = d.notes
            if status_ok:                                       # remember what the older tables say after all this
                js.tables_seen = (_tables_state(s, [d.url])[d.url][0]) or ""


def mark_synced(final: dict, profile_id: int, db_path: str = DB_PATH) -> None:
    """Record what the sheet and database now agree on, per sheet. Call it only once the sheet really holds these."""
    now = utcnow()
    with session_scope(db_path) as s:
        existing = {}
        for part in _chunks(list(final)):
            existing.update({x.job_url: x for x in s.scalars(
                select(SheetSync).where(SheetSync.job_url.in_(part), SheetSync.profile_id == profile_id))})
        for url, (status, notes) in final.items():
            row = existing.get(url)
            if row is None:
                if status or notes:
                    s.add(SheetSync(job_url=url, profile_id=profile_id, synced_status=status, synced_notes=notes,
                                    synced_at=now))
            else:
                row.synced_status, row.synced_notes, row.synced_at = status, notes, now


def _finish(plan: Plan, write_sheet, db_path: str) -> Result:
    """Update the database, hand the sheet its changes, then record what now matches."""
    writes = R.sheet_writes(plan.decisions)
    apply_plan(plan, db_path)
    wrote = True
    if writes:
        wrote = bool(write_sheet(writes)) if write_sheet is not None else False
    final = R.final_values(plan.decisions)
    if not wrote:        # the sheet wasn't updated (Excel open?): leave those jobs for the next sync
        final = {u: v for u, v in final.items() if u not in writes}
    mark_synced(final, plan.profile_id, db_path)
    return Result(plan, writes, wrote)


def sync(rows: list[dict], profile_id: int, write_sheet=None, dry_run: bool = False,
         db_path: str = DB_PATH) -> Result:
    """The whole sync for one sheet.

    write_sheet(writes) is called with {url: {"status": ..., "notes": ...}} and must return True once the sheet holds
    them. With dry_run nothing is written anywhere; the Result shows what would be.
    """
    plan = make_plan(rows, profile_id, db_path)
    if dry_run:
        return Result(plan, R.sheet_writes(plan.decisions), False, dry_run=True)
    return _finish(plan, write_sheet, db_path)


def settle(plan: Plan, choices: dict[str, str], write_sheet=None, db_path: str = DB_PATH) -> Result:
    """Settle conflicts: choices maps job_url -> "sheet" or "database". Jobs left out of `choices` stay in conflict.
    Everything else in the plan is applied too, as in sync()."""
    for d in plan.conflicts:
        if d.url in choices:
            R.override(d, choices[d.url])
    return _finish(plan, write_sheet, db_path)


# ------------------------------------------------------------------------------------ self-check

def selftest() -> None:
    """Runs the main cases against a throwaway database. Prints OK or raises AssertionError."""
    import os
    import tempfile
    from db.session import create_tables, get_engine
    from db.models import Profile

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        path = os.path.join(tmp, "selftest.sqlite")
        engine = get_engine(path)
        create_tables(engine)
        with session_scope(path) as s:
            s.add_all([Profile(name="a"), Profile(name="b"), Job(job_url="u1", title="T", company="C", site="linkedin")])
            s.add(Tracking(job_url="u1", stage="applied", applied_on="2026-11-01", updated_on="2026-11-01"))
        with session_scope(path) as s:
            pa, pb = [s.scalar(select(Profile.id).where(Profile.name == n)) for n in ("a", "b")]

        def sheet(status="", notes=""):
            return {"job_url": "u1", "status": status, "notes": notes}

        def writer(box):
            def write(writes):
                box.update(writes["u1"]) if "u1" in writes else None
                return True
            return write

        def row_state():
            with session_scope(path) as s:
                js = s.scalar(select(JobStatus).where(JobStatus.job_url == "u1"))
                n = len(s.scalars(select(StatusHistory)).all())
                return js.status, js.changed_by, js.notes, n

        # 1. first sync, old label, the bot had applied: recorded as the program's, cell tidied to "applied"
        box = {}
        r = sync([sheet("auto-applied")], pa, writer(box), db_path=path)
        assert box.get("status") == "applied" and row_state()[:2] == ("applied", "program"), row_state()
        # 2. in step now: nothing to do
        assert not sync([sheet("applied")], pa, db_path=path).sheet_writes
        # 3. you type "interview" in sheet a: database, tracking and applications follow
        r = sync([sheet("interview")], pa, writer({}), db_path=path)
        assert row_state()[:2] == ("interview", "sheet")
        with session_scope(path) as s:
            assert s.scalar(select(Tracking.stage).where(Tracking.job_url == "u1")) == "interview"
            assert s.scalar(select(Application.status)) == "applied"
        # 4. the other profile's sheet (blank) catches up
        box = {}
        sync([sheet("")], pb, writer(box), db_path=path)
        assert box.get("status") == "interview", box
        # 5. you type "offer" while the program sets the stage to "rejected": a conflict, nothing overwritten
        with session_scope(path) as s:
            t = s.scalar(select(Tracking).where(Tracking.job_url == "u1"))
            t.stage = "rejected"
        before = row_state()
        r = sync([sheet("offer")], pa, writer({}), db_path=path)
        assert len(r.plan.conflicts) == 1 and row_state() == before
        # 6. you choose the database's value
        box = {}
        r = settle(make_plan([sheet("offer")], pa, path), {"u1": "database"}, writer(box), db_path=path)
        assert box.get("status") == "rejected" and row_state()[:2] == ("rejected", "program"), (box, row_state())
        # 7. unknown text keeps what you wrote in notes
        box = {}
        sync([sheet("rejected via email")], pa, writer(box), db_path=path)
        assert row_state()[0] == "other" and "rejected via email" in row_state()[2] and box.get("status") == "other"
        engine.dispose()
    print("status sync self-check: OK")


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        selftest()
    else:
        print("This is a library. Check it with:  python -m core.status_sync --selftest")
