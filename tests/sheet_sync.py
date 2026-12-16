"""Checks the sheet and database sync on a temporary database. Run it:  python -m tests.sheet_sync"""

from sqlalchemy import select

from db.engine import session_scope
from db.models import Application, Job, JobStatus, StatusHistory, Tracking
from sheet.db_sync import make_plan, settle, sync


def selftest() -> None:
    """Runs the main cases against a throwaway database. Prints OK or raises AssertionError."""
    import os
    import tempfile
    from db.engine import create_tables, get_engine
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
    selftest()
