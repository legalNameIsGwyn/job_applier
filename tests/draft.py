"""Checks the command that drafts an answer (tools/draft.py). No model, no network, a temporary database. Run it:  python -m tests.draft"""

import builtins
import contextlib
import io
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

os.environ["JOBS_DB"] = str(Path(tempfile.mkdtemp()) / "jobs.sqlite")   # before anything reads the settings

import config.apply_settings as apply_settings
import config.settings as settings
import tools.draft as draft
from applying import current_job
from db.active_profile import select_profile
from db.writes import init_db, save_job
from runtime import run_lock, run_log
from runtime.process_info import process_start

A, B = "https://www.linkedin.com/jobs/view/111", "https://jobs.lever.co/acme/2222-aaaa"
POSTING = {"@type": "JobPosting", "title": "Clerk", "hiringOrganization": {"name": "Beta"}, "description": "<p>" + "You answer the phones and keep the files in order. " * 10 + "</p>"}


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


@contextlib.contextmanager
def typing(*replies):
    """You, at the keyboard."""
    left, real = list(replies), builtins.input
    builtins.input = lambda _prompt="": left.pop(0)
    try:
        yield left
    finally:
        builtins.input = real


def line(time: str, what: str, job: str) -> str:
    return f'[2026-12-22 {time}]: APPLY/job {what} | job="{job}" | ats="lever"'


def which_job(folder: Path) -> None:
    lines = [line("09:00:00", "start", "old"), line("10:00:01", "start", A), line("10:05:00", "finished", A), "[2026-12-22 10:05:01]: FILL/x | value=\"y\"",
             line("10:06:00", "start", B), line("10:07:00", "start", A)]
    check("the jobs a run has open, the latest last", current_job.still_open(lines, "2026-12-22 10:00:00"), [B, A])
    apply_settings.LOCK_DIR, settings.LOG_DIR = folder / "locks", folder / "logs"
    check("no run, no job", current_job.open_now(), ([], None))
    lock = run_lock.lock_dir() / "attended-1.lock"
    started = f"{datetime.now():%Y-%m-%d} 00:00:00"
    held = dict(mode="attended", pid=os.getpid(), process_started=process_start(os.getpid()), started=started, command="apply.py --top 3 --profile software")
    lock.write_text(json.dumps(held), encoding="utf-8")
    run_log.log("APPLY", "job start", job=A)
    check("the job of a run in another window, and its profile", current_job.open_now(), ([A], "software"))
    lock.write_text(json.dumps(dict(held, pid=999999)), encoding="utf-8")
    check("a run that is gone doesn't count", current_job.open_now(), ([], None))


def named() -> None:
    for url, title in ((A, "Leasing Administrator"), (B, "Office Clerk")):
        save_job(dict(job_url=url, title=title, company="Acme", location="Lomita, CA", description="Greet residents.", site="linkedin", apply_url=url), dict(match_score=7.0, matched_skills=[], gaps=[]))
    save_job(dict(job_url="https://jobs.lever.co/dot/1", title="Cook", company="Dotted Corp.", location="", description="Cook.", site="lever"), dict(match_score=5.0, matched_skills=[], gaps=[]))
    check("a link in another form", draft.named_job("https://www.linkedin.com/jobs/search/?currentJobId=111")["title"], "Leasing Administrator")
    check("the form of a job you have", draft.named_job(B + "/apply?utm_source=x")["title"], "Office Clerk")
    check("part of the title", draft.named_job("leasing")["description"], "Greet residents.")
    check("a company with a dot in its name", draft.named_job("Dotted Corp.")["title"], "Cook")
    with typing("9", "2"), contextlib.redirect_stdout(io.StringIO()):
        job = draft.job_open_now([A, B, "https://not.saved/1"])
    check("two jobs open: you pick one", job["title"], "Leasing Administrator")
    draft._page = lambda _url: f"<script type='application/ld+json'>{json.dumps(POSTING)}</script>"
    check("a page that isn't in the database is read", draft.named_job("https://careers.beta.com/jobs/5")["company"], "Beta")
    check("and not saved", draft.saved_job("https://careers.beta.com/jobs/5"), None)
    draft._page = lambda _url: "<h1>Hello</h1>"
    with typing("Cook", "Diner"):
        check("a page that says nothing: you say which job", draft.named_job("https://careers.beta.com/jobs/6")["title"], "Cook")


def answers() -> None:
    asked, copied = [], []
    replies = iter(["one", None, "two", "three"])

    def model(question, _resume, job, note="", before="", max_words=0):
        asked.append((note, before, max_words))
        return next(replies)

    draft.draft_answer, draft.copy = model, copied.append
    with typing("Please tell us", "about you.", ""):
        check("a question over several lines", draft.ask_question(), "Please tell us about you.")
    out = io.StringIO()
    with typing("n", "mention the register", "c", ""), contextlib.redirect_stdout(out):
        draft.talk("Why?", dict(title="Clerk"), 50, "")
    check("another one is tried again, a note is kept", asked, [("", "", 50), ("", "one", 50), ("", "one", 50), ("mention the register", "two", 50)])
    check("the last one is copied", copied, ["three"])

    def off(*_args, **_more):
        asked.append("off")
        print("(could not draft: the model is off)")
    draft.draft_answer = off
    asked.clear()
    check("the model is off: said once", (draft.write("Why?", {}, 50), asked), (None, ["off"]))


def main() -> None:
    select_profile(None)
    init_db()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        which_job(Path(name))
        named()
        answers()
    print("\nAll draft checks passed.")


if __name__ == "__main__":
    main()
