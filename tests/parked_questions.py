"""Checks that a parked job saves everything that needs you, not only the first question. Run it:  python -m tests.parked_questions

Nothing is sent: the page is written here, the model is never called and the database is a temporary one.
"""

import sqlite3
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright
from sqlalchemy import select

import applying.one_job as one_job
import applying.sites.standard_form as standard_form
from applying.answers.engine import Answerer
from applying import question_pictures
from applying.answers.matching import question_key
from applying.park_reasons import Blocked, UNKNOWN_QUESTION
from db.apply_queries import parked_jobs
from db.engine import create_tables, get_engine, session_scope
from db.models import Application, Job
from db.writes import init_db, record_parked
from runtime.run_mode import set_parking
from tests.form_filling import RESUME, _documents

JOB = {"job_url": "https://jobs.example.test/1", "title": "Tester", "company": "Acme"}
DRAFT = "Because I like careful work. " * 6
PAGE = """
<label for=n>Full Name *</label><input type=text id=n>
<label for=c>Favourite colour *</label><select id=c><option value=''>Select<option>Red<option>Blue</select>
<label for=w>Why do you want this job? *</label><textarea id=w></textarea>
<label for=p>Parking space number *</label><input type=text id=p>
<label for=a><input type=checkbox id=a required> I am a licensed pilot</label>
<label for=e>Email *</label><input type=email id=e>
<button onclick="document.title='SENT'">Submit application</button>"""
WANTED = [{"label": "Favourite colour", "kind": "select", "options": ["Red", "Blue"]},
          {"label": "Parking space number", "kind": "text", "options": []},
          {"label": "Why do you want this job?", "kind": "textarea", "options": [], "draft": DRAFT},
          {"label": "I am a licensed pilot", "kind": "checkbox", "why": "required checkbox, left for you"}]


def _check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def main() -> None:
    standard_form.review_page = lambda *args: None
    one_job.load_resume = lambda: RESUME
    saved = []
    one_job.save_fill_report = lambda folder, job, url, ats, pages, result, verdict: saved.append((pages, result))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, sync_playwright() as p:
        files = _documents(folder)
        question_pictures.FOLDER = Path(folder) / "pictures"
        one_job.document_files = lambda job: files
        browser = p.chromium.launch(headless=True)
        for ats in ("greenhouse", "adp"):
            page = browser.new_page()
            page.route("**/*", lambda route: route.fulfill(body=PAGE, content_type="text/html"))
            page.close = lambda: None
            answerer = Answerer(RESUME, JOB, ask=lambda prompt: "", learned_file=Path(folder) / "learned.json", ask_unknown=True, drafter=lambda q: DRAFT)
            set_parking(True)
            try:
                one_job.apply_to_job(type("Context", (), {"new_page": lambda self: page})(), JOB, JOB["job_url"], ats, answerer=answerer)
                raise AssertionError("the job was not parked")
            except Blocked as b:
                blocked = b
            _check(f"{ats}: it parks for its questions", (blocked.reason, blocked.detail), (UNKNOWN_QUESTION, "Favourite colour; Parking space number"))
            _check(f"{ats}: every question, the full draft and the box are kept", blocked.questions, WANTED)
            _check(f"{ats}: the fields after the first question are filled too", page.input_value("#e"), "jane@example.com")
            _check(f"{ats}: the page is in the fill report", (len(saved[-1][0]), saved[-1][1]), (1, "parked"))
            _check(f"{ats}: nothing is submitted", page.title(), "")
            _check(f"{ats}: a picture of each question, and of the page", [bool(question_pictures.picture_of(JOB["job_url"], question_key(q["label"]))) for q in WANTED] + [bool(question_pictures.page_picture(JOB["job_url"]))], [True] * 5)
        page = browser.new_page()   # the next try, with what you answered from Discord
        page.route("**/*", lambda route: route.fulfill(body=PAGE, content_type="text/html"))
        page.close = lambda: None
        given = {"favourite colour": "Blue", "parking space number": "12", "why do you want this job": "My own words.", "i am a licensed pilot": "Yes"}
        job = {**JOB, "given": given}
        answerer = Answerer(RESUME, job, learned_file=Path(folder) / "learned.json", ask_unknown=True, drafter=lambda q: DRAFT)
        one_job.apply_to_job(type("Context", (), {"new_page": lambda self: page})(), job, JOB["job_url"], "greenhouse", ask=lambda prompt: "", answerer=answerer)
        _check("your answers are used on the next try", (page.input_value("#c"), page.input_value("#p"), page.input_value("#w"), page.is_checked("#a")),
               ("Blue", "12", "My own words.", True))
        _check("and nothing is left", saved[-1][0][0].attention, [])
        browser.close()

        db = str(Path(folder) / "jobs.sqlite")
        init_db(db)
        with session_scope(db) as s:
            s.add(Job(job_url=JOB["job_url"], title="Tester", company="Acme"))
        record_parked(JOB["job_url"], blocked.reason, blocked.detail, db_path=db, questions=blocked.questions)
        _check("the parked list gives them back", parked_jobs(db_path=db)[0]["questions"], WANTED)
        record_parked(JOB["job_url"], "sign-in needed", db_path=db)
        _check("parked again for another reason: the old questions are gone", parked_jobs(db_path=db)[0]["questions"], [])
        get_engine(db).dispose()

        old = str(Path(folder) / "old.sqlite")   # a database from before this column
        create_tables(get_engine(old))
        get_engine(old).dispose()
        with sqlite3.connect(old) as conn:
            conn.execute("ALTER TABLE applications DROP COLUMN park_questions")
        conn.close()
        from db.schema_patch import add_missing_columns
        add_missing_columns(get_engine(old))
        with session_scope(old) as s:
            _check("an older database gets the column", s.scalars(select(Application.park_questions)).all(), [])
        get_engine(old).dispose()
    print("\nAll parked question checks passed.")


if __name__ == "__main__":
    main()
