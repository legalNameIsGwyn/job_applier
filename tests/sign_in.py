"""Checks that jobs needing a sign-in come last, and that you get the page to sign in on. Run it:  python -m tests.sign_in

The database is a temporary one, nothing is opened in a browser and nothing is sent.
"""

import shutil
import sqlite3
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import applying.parked as parked_run
import applying.run_pass as run_pass
from applying.sign_in import by_hand, last, mark, marked, needs_sign_in
from db import remote as db_remote
from db.apply_queries import get_candidates, parked_jobs
from db.engine import get_engine, session_scope
from db.models import Job, JobScore
from db.sign_in_sites import blocked, clear, known, site
from db.writes import init_db, record_application, record_parked
from remote.messages import help_message
from remote.sign_in_desk import hand_card, why_yours
from remote.what_you_need import history_text
from views import ui


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def whole_run() -> None:
    """A run with only sign-in jobs: they are parked with their link, and no browser is opened."""
    saved = {k: getattr(run_pass, k) for k in ("init_db", "auto_sync", "get_candidates", "drop_filtered", "find_employer_links", "resolve_via_linkedin", "check_open", "open_profile", "full_auto", "show_parked_summary")}
    kept, parks, opened = parked_run.record_parked, [], []
    job = dict(title="Clerk", company="Acme", job_url="https://x.test/9", apply_url="https://acme.wd5.myworkdayjobs.com/x/job/1", match_score=8.0, sign_in=False)
    run_pass.init_db = run_pass.auto_sync = run_pass.show_parked_summary = run_pass.find_employer_links = run_pass.resolve_via_linkedin = lambda *a, **k: None
    run_pass.drop_filtered, run_pass.check_open = lambda jobs: jobs, lambda link: "open"
    run_pass.open_profile = lambda p: opened.append(1)
    parked_run.record_parked = lambda url, reason, detail="", **more: parks.append((url, reason, more["apply_url"]))
    wanted = [("https://x.test/9", "sign-in needed", job["apply_url"])]
    mine = dict(job, job_url="https://x.test/10", by_hand=True)
    run_pass.get_candidates = lambda *a, **k: [job, mine]
    try:
        for auto, only in ((True, False), (False, False), (True, True)):
            parks.clear()
            run_pass.full_auto = lambda: auto
            result = run_pass.run(5, 5, 7, parallel=1, sign_in_only=only)
            yours = [] if only and not auto else [("https://x.test/10", "you send it yourself", job["apply_url"])]
            check(f"a run (full-auto {auto}, --sign-in {only}): parked with its link, nothing opened", (parks, opened, result.handled), (wanted + yours, [], 1 + len(yours)))
        parks.clear()
        run_pass.run(5, 5, 7, list_only=True, parallel=1)
        check("--list parks nothing", parks, [])
    finally:
        parked_run.record_parked = kept
        for k, v in saved.items():
            setattr(run_pass, k, v)


def sites_that_stop_bots(db: str) -> None:
    """A bot check makes that job yours, and every other job on its site, until you clear the site."""
    with session_scope(db) as s:
        s.add_all([Job(job_url=f"https://x.test/{n}", title=f"Job {n}", company="Acme") for n in (7, 8, 9, 10)])
    icims = lambda n, who="acme": f"https://careers-{who}.icims.com/jobs/{n}/job"
    record_parked("https://x.test/7", "bot or human check", "careers-acme.icims.com: a Cloudflare check", apply_url=icims(7), ats="icims", db_path=db)
    record_parked("https://x.test/8", "unknown required question", apply_url=icims(8, "other"), ats="icims", db_path=db)
    record_parked("https://x.test/9", "bot or human check", apply_url="https://boards.greenhouse.io/acme/jobs/9", ats="greenhouse", db_path=db)
    record_parked("https://x.test/10", "unknown required question", apply_url="https://boards.greenhouse.io/acme/jobs/10", ats="greenhouse", db_path=db)
    rows = lambda: {j["job_url"].rsplit("/", 1)[1]: j for j in db_remote.parked(db_path=db)}
    found = rows()
    check("a bot check: that job and its site's other jobs are yours; a board many employers share is not remembered",
          ([by_hand(found[n]) for n in ("7", "8", "9", "10")], "icims.com" in blocked(db), "greenhouse.io" in blocked(db)), ([True, True, True, False], True, False))
    check("--parked sees it the same way", {j["job_url"].rsplit("/", 1)[1]: by_hand(j) for j in parked_jobs(db_path=db) if j["job_url"][-1] in "78"}, {"7": True, "8": True})
    check("Discord says why", ("showed a bot check" in why_yours(found["7"]), "icims.com stopped the bot before" in why_yours(found["8"]), "tools.signin clear icims.com" in why_yours(found["8"])), (True, True, True))
    check("clear: only a site that stopped the bot", (clear("nowhere.test", db), clear(" ICIMS.com", db), "icims.com" in blocked(db)), (False, True, False))
    found = rows()
    check("cleared: its other jobs come back, the one that met the check stays yours", (by_hand(found["7"]), by_hand(found["8"])), (True, False))
    record_application("https://x.test/7", "applied", db_path=db)
    check("finishing an old one doesn't bring the site back", "icims.com" in blocked(db), False)
    record_parked("https://x.test/8", "bot check after Submit", apply_url=icims(8, "other"), ats="icims", db_path=db)
    check("a new bot check there: remembered again", ("icims.com" in blocked(db), by_hand(rows()["8"])), (True, True))


def main() -> None:
    check("Workday always needs a sign-in", (needs_sign_in({}, "workday"), needs_sign_in({"ats": "Workday"}), needs_sign_in({}, "greenhouse")), (True, True, False))
    check("so does a job parked at a sign-in page, or one you marked", (needs_sign_in({"reason": "sign-in needed"}), needs_sign_in({"sign_in": True}), needs_sign_in({"reason": "unknown required question"})), (True, True, False))
    run_pass._cfg.SIGN_IN_SITES = []
    import applying.sign_in as sign_in
    sign_in._cfg.SIGN_IN_SITES = []
    check("SIGN_IN_SITES = []: Workday is like any other site", needs_sign_in({}, "workday"), False)
    sign_in._cfg.SIGN_IN_SITES = ["workday"]
    check("last keeps the order of each part", last([1, 2, 3, 4, 5], lambda n: n % 2 == 0), ([1, 3, 5], [2, 4]))

    asked, walls = set(), set()
    run_pass.known, run_pass.blocked = (lambda: asked), (lambda: walls)
    ready = [({"title": "A"}, "l", "workday"), ({"title": "B"}, "l", "greenhouse"), ({"title": "C", "sign_in": True}, "l", "lever"), ({"title": "D"}, "l", "ashby")]
    split = lambda rows: tuple([r[0]["title"] for r in part] for part in run_pass.split_sign_ins(rows))
    check("a run: without the sign-in jobs while there are others", split(ready), (["B", "D"], ["A", "C"]))
    check("nothing else left: still not opened", split([ready[0], ready[2]]), ([], ["A", "C"]))
    asked.add("schooljobs.com")
    check("another job on a site that asked before", split([({"title": "S"}, "https://www.schooljobs.com/careers/x/jobs/2", "custom"), ready[1]]), (["B"], ["S"]))
    walls.add("icims.com")
    stopped = [({"title": "I", "company": "Acme", "job_url": "https://x.test/i"}, "https://careers-acme.icims.com/jobs/1/job", "icims"), ready[1]]
    check("a job on a site that stopped the bot: not opened either", (split(stopped), stopped[0][0].get("bot_site"), by_hand(stopped[0][0])), ((["B"], ["I"]), True, True))
    parks, kept = [], parked_run.record_parked
    parked_run.record_parked = lambda url, reason, detail="", **more: parks.append((url, reason, detail))
    try:
        run_pass.hand_over([stopped[0], ({"title": "W", "company": "Acme", "job_url": "https://x.test/w"}, "https://a.wd5.myworkdayjobs.com/x/job/1", "workday")], [])
    finally:
        parked_run.record_parked = kept
    check("handed over, saying why", parks, [("https://x.test/i", "the site stops bots", "icims.com stopped the bot before"), ("https://x.test/w", "sign-in needed", "not opened: you apply yourself")])
    walls.clear()
    for url, wanted in [("https://recruiting2.ultipro.com/A/JobBoard/1", "ultipro.com"), ("https://jobs.town.ca.us/1", "town.ca.us"), ("https://boards.greenhouse.io/acme/jobs/1", None), ("https://www.indeed.com/viewjob?jk=1", None), (None, None)]:
        check(f"the site of {url}", site(url), wanted)
    whole_run()

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        before, db = str(Path(name) / "before.sqlite"), str(Path(name) / "jobs.sqlite")
        init_db(before)
        with session_scope(before) as s:
            s.add(Job(job_url="https://x.test/old", title="Old", company="Acme"))
        get_engine(before).dispose()
        old = sqlite3.connect(before)   # a database from before this change: jobs has no sign_in column
        old.execute("ALTER TABLE jobs DROP COLUMN sign_in")
        old.commit()
        old.close()
        shutil.copy(before, db)
        init_db(db)
        check("an old database gets the column, and its jobs count as not marked", [r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(jobs)")].count("sign_in"), 1)
        with session_scope(db) as s:
            check("the old job is there, not marked", bool(s.query(Job).filter_by(job_url="https://x.test/old").one().sign_in), False)
            for n in range(1, 5):
                job = Job(job_url=f"https://x.test/{n}", title=f"Job {n}", company="Acme", site="linkedin")
                s.add(job)
                s.flush()
                s.add(JobScore(job_id=job.id, profile_id=1, status="scored", match_score=9 - n, scored_at=datetime.now() - timedelta(hours=1)))
        check("mark", (mark("https://x.test/1", db_path=db), mark("https://x.test/nope", db_path=db), [j["job_url"] for j in marked(db)]), (True, False, ["https://x.test/1"]))
        rows = get_candidates(5, 7, set, db_path=db)
        check("the mark comes with the job", {r["job_url"]: r["sign_in"] for r in rows}, {"https://x.test/1": True, "https://x.test/2": False, "https://x.test/3": False, "https://x.test/4": False})
        check("unmark", (mark("https://x.test/1", False, db), marked(db)), (True, []))

        record_parked("https://x.test/1", "sign-in needed", "acme.test", db_path=db)
        record_parked("https://x.test/2", "unknown required question", db_path=db)
        record_parked("https://x.test/3", "application form not found", ats="workday", db_path=db)
        record_parked("https://x.test/4", "application form not found", db_path=db)
        mark("https://x.test/4", db_path=db)
        found = {j["job_url"]: needs_sign_in(j) for j in db_remote.parked(db_path=db)}
        check("parked jobs: parked at a sign-in, Workday, and marked", found, {"https://x.test/1": True, "https://x.test/2": False, "https://x.test/3": True, "https://x.test/4": True})

        with session_scope(db) as s:
            s.add_all([Job(job_url="https://x.test/5", title="Job 5", company="Acme"), Job(job_url="https://x.test/6", title="Job 6", company="Acme")])
        record_parked("https://x.test/5", "sign-in needed", apply_url="https://www.schooljobs.com/careers/a/jobs/1", ats="custom", db_path=db)
        record_parked("https://x.test/5", "error while filling", "window closed", db_path=db)
        record_parked("https://x.test/6", "application form not found", apply_url="https://schooljobs.com/careers/b/jobs/2", ats="custom", db_path=db)
        found = {j["job_url"][-1]: needs_sign_in(j) for j in db_remote.parked(db_path=db)}
        check("another reason later doesn't make it forget, and the site is remembered", (found["5"], found["6"], known(db)), (True, True, {"schooljobs.com"}))
        for n in "56":
            record_application(f"https://x.test/{n}", "skipped", db_path=db)
        shown = []
        parked_run.parked_jobs = lambda url=None: parked_jobs(url, db)
        parked_run.init_db = parked_run.auto_sync = lambda *a: None
        parked_run.ui = SimpleNamespace(**{k: getattr(ui, k) for k in dir(ui) if not k.startswith("_")})
        parked_run.ui.job_head = lambda title, *a: shown.append(title.split()[-1])
        parked_run.ui.decision = parked_run.ui.note = parked_run.ui.heading = parked_run.ui.show = lambda *a, **k: None
        parked_run.run_parked(5, list_only=True)
        check("apply.py --parked: the best score first, sign-ins last", shown, ["2", "1", "3", "4"])
        shown.clear()
        parked_run.run_parked(5, list_only=True, sign_in_only=True)
        check("apply.py --parked --sign-in", shown, ["1", "3", "4"])
        record_parked("https://x.test/3", "you send it yourself", "bot check", db_path=db)
        record_parked("https://x.test/3", "error while filling", "x", db_path=db)
        shown.clear()
        parked_run.run_parked(5, list_only=True, sign_in_only=True)
        check("one you send yourself is never opened, not even by --sign-in, also after another reason", (shown, needs_sign_in(next(j for j in parked_jobs(db_path=db) if j["job_url"].endswith("/3")))), (["1", "4"], True))
        rows = [j for j in db_remote.parked(db_path=db) if j["job_url"].endswith("/3")]
        check("and Discord says so", "You send this one yourself" in hand_card({**rows[0], "link": "https://acme.test"}, dict(documents=[], answers=[], history="", problem=""))[0].description, True)
        sites_that_stop_bots(db)

    state = {"token": "t", "reason": "sign-in needed", "detail": "acme.test", "sent": False, "until": 1e10, "address": "https://acme.test/login"}
    embed, view = help_message({"id": 1, "title": "Clerk"}, state)
    check("Discord: the page to sign in on, and where", ("https://acme.test/login" in embed.description, "program's window" in embed.description, "Done, go on" in [c.label for c in view.children]), (True, True, True))
    embed, _view = help_message({"id": 1, "title": "Clerk"}, {**state, "address": "javascript:alert(1)"})
    labels = lambda st: [c.label for c in help_message({"id": 1, "title": "Clerk"}, st)[1].children]
    check("Discord: you can send it yourself, from a page that needs you and after a bot check", ["I'll send it myself" in labels(state), "It didn't, I'll send it myself" in labels({**state, "reason": "bot check after Submit", "sent": True})], [True, True])
    check("only a real web address is shown", "javascript" in embed.description, False)
    embed, _view = help_message({"id": 1, "title": "Clerk"}, {**state, "reason": "application form not found"})
    check("and only at a sign-in", "acme.test/login" in embed.description, False)
    resume = {"experience": [{"role": "Clerk", "company": "Corner Shop", "years": "11/2025 - Present", "bullets": ["Served people."]}], "education": [{"school": "State", "degree": "BS"}]}
    check("your work history as text", history_text(resume), "Employer: Corner Shop\nJob title: Clerk\nDates: 11/2025 - Present\nDuties:\nServed people.\n\nSchool: State\nDegree: BS")
    print("\nAll sign-in checks passed.")


if __name__ == "__main__":
    main()
