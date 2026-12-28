"""Checks what  python -m tools.recheck_jobs --availability  does with each answer a site can give. Run it:  python -m tests.recheck_saved

The database is a temporary one, the applications list is made up here, and no site is asked.
"""

import tempfile
from pathlib import Path

import still_open.recheck_saved as recheck
from db.engine import get_engine, session_scope
from db.models import Application, Job
from db.writes import init_db

ANSWERS = {"https://x.test/open": "open", "https://x.test/closed": "closed", "https://x.test/maybe": "maybe_closed",
           "https://x.test/unknown": "unknown", "https://x.test/last": "open"}


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def main() -> None:
    written = {}
    kept = recheck.file_io.sheet_enabled, recheck.job_rows.open_rows, recheck.job_rows.update_rows
    recheck.file_io.sheet_enabled = lambda: True
    recheck.job_rows.open_rows = lambda: [dict(job_url=url, title=url.rsplit("/", 1)[1], company="Acme", last_checked="", date="") for url in ANSWERS]
    recheck.job_rows.update_rows = written.update
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        db = str(Path(folder) / "jobs.sqlite")
        try:
            init_db(db)
            with session_scope(db) as s:
                for url in ANSWERS:
                    s.add(Job(job_url=url, title="Tester", company="Acme"))
            counts = recheck.recheck_stored(db_path=db, days=0, check=ANSWERS.get, sleep=lambda seconds: None)
            check("every job is asked about, also after one that may be closed", (counts["checked"], counts["open"], counts["closed"], counts["no_answer"]), (3, 2, 1, 2))
            check("one that may be closed is left for you, like one without an answer", [row["title"] for row in counts["unanswered"]], ["maybe", "unknown"])
            with session_scope(db) as s:
                closed = [url for url, in s.query(Job.job_url).join(Application, Application.job_id == Job.id).filter(Application.status == "closed")]
                asked_again = sorted(url.rsplit("/", 1)[1] for url, in s.query(Job.job_url).filter(Job.last_checked.is_(None)))
            check("only the closed one is marked closed", (closed, [url for url, new in written.items() if new.get("status")]), (["https://x.test/closed"], ["https://x.test/closed"]))
            check("the unclear ones are asked about again next time", asked_again, ["maybe", "unknown"])
        finally:
            recheck.file_io.sheet_enabled, recheck.job_rows.open_rows, recheck.job_rows.update_rows = kept
            get_engine(db).dispose()
    print("\nAll availability checks passed.")


if __name__ == "__main__":
    main()
