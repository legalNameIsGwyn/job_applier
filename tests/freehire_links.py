"""Checks that freehire jobs leading to LinkedIn get both employer-link lookups. Run it:  python -m tests.freehire_links

The database is a temporary one. No site is contacted and no browser is opened.
"""

import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

import applying.links.company_boards as company_boards
import applying.links.employer_links as links
import applying.links.linkedin_batch as batch
import applying.links.linkedin_lookup as lookup
import playwright.sync_api as playwright_api
from applying.links.link_markers import EASY_APPLY, NO_LINK
from db.engine import get_engine, session_scope
from db.models import Application, Job
from db.writes import clear_missing_link_markers, init_db, record_application, set_apply_url

FREEHIRE = "https://freehire.me/jobs/"
LINKEDIN = "https://www.linkedin.com/jobs/view/"
EMPLOYER = "https://boards.greenhouse.io/acme/jobs/1"


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


class NoBrowser:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def main() -> None:
    folder = Path(tempfile.mkdtemp())
    db = str(folder / "jobs.sqlite")
    leads, boards, outcomes = {}, {}, {}   # what freehire, the company boards and LinkedIn answer
    asked, searched, opened, parks = [], [], [], []

    def go(url, session=None):
        asked.append(url)
        return leads.get(url)

    class Finder:
        def find(self, company, title, location=""):
            searched.append(title)
            return boards.get(title)

    def resolve(context, urls, *args, **kwargs):
        opened.extend(urls)
        return {u: outcomes[u] for u in urls if u in outcomes}

    save = lambda url, link: set_apply_url(url, link, db)
    patches = [(links.freehire, "resolve_apply_link", go), (links, "set_apply_url", save), (lookup, "set_apply_url", save),
               (company_boards, "LinkFinder", Finder), (batch, "resolve_links", resolve),
               (lookup, "record_application", lambda *a, **k: record_application(*a, **k, db_path=db)),
               (lookup, "park_job", lambda job, link, *a: parks.append((job["job_url"], link))),
               (lookup, "open_profile", lambda p: SimpleNamespace(close=lambda: None)),
               (lookup.daily_limits, "linkedin_allowance", lambda: 10), (playwright_api, "sync_playwright", NoBrowser)]
    kept = [(where, name, getattr(where, name)) for where, name, _ in patches]
    for where, name, new in patches:
        setattr(where, name, new)

    def job(url, title="Clerk", link=None):
        with session_scope(db) as s:
            s.add(Job(job_url=url, title=title, company="Acme", apply_url=link))
        return dict(job_url=url, title=title, company="Acme", location="", apply_url=link)

    def stored(url):
        with session_scope(db) as s:
            return s.query(Job).filter_by(job_url=url).one().apply_url

    try:
        init_db(db)

        leads.update({FREEHIRE + "a": LINKEDIN + "1", FREEHIRE + "b": LINKEDIN + "2", FREEHIRE + "c": EMPLOYER,
                      FREEHIRE + "d": "https://www.indeed.com/viewjob?jk=1"})
        boards["On a board"] = EMPLOYER
        a, b, c, d = job(FREEHIRE + "a", "On a board"), job(FREEHIRE + "b", "Not there"), job(FREEHIRE + "c", "Direct"), job(FREEHIRE + "d", "Indeed")
        native, known = job(LINKEDIN + "9", "Native"), job(LINKEDIN + "8", "Known", EMPLOYER)
        links.find_employer_links([a, b, c, d, native, known])
        check("board search: LinkedIn jobs, from freehire or not, and no others", searched, ["On a board", "Not there", "Native"])
        check("the results are saved", (stored(a["job_url"]), stored(b["job_url"]), stored(native["job_url"])), (EMPLOYER, NO_LINK, NO_LINK))
        check("a job found on a board can be filled", links.target_for(a), (EMPLOYER, "greenhouse", None))
        check("one that leads to Indeed is still left out", (links.target_for(d)[1], bool(links.target_for(d)[2])), ("indeed", True))
        searched.clear()
        links.find_employer_links([a, b, native])
        check("nothing is searched for twice", searched, [])

        outcomes.update({LINKEDIN + "2": ("link", EMPLOYER + "2"), LINKEDIN + "9": ("easy", None)})
        check("LinkedIn check: one link found", lookup.resolve_via_linkedin([a, b, c, d, native, known]), 1)
        check("it opens the LinkedIn postings, not freehire", opened, [LINKEDIN + "2", LINKEDIN + "9"])
        check("the employer's link is saved on the freehire job", stored(b["job_url"]), EMPLOYER + "2")
        check("LinkedIn's own jobs work as before", stored(native["job_url"]), EASY_APPLY)

        opened.clear()
        leads.update({FREEHIRE + n: LINKEDIN + n for n in "efghi"})
        e, f, g, h, i = (job(FREEHIRE + n, n) for n in "efghi")   # the board search is off: they were never looked at
        outcomes.update({LINKEDIN + "e": ("easy", None), LINKEDIN + "f": ("closed", None), LINKEDIN + "g": ("blocked", None), LINKEDIN + "h": ("unknown", None)})
        jobs = [e, f, g, h, i]
        lookup.resolve_via_linkedin(jobs)
        check("without the board search they are opened too", opened, [LINKEDIN + n for n in "efghi"])
        check("Easy Apply is a final answer", (stored(e["job_url"]), "Easy Apply" in links.target_for(e)[2]), (EASY_APPLY, True))
        with session_scope(db) as s:
            closed = s.query(Application).join(Job, Job.id == Application.job_id).filter(Job.job_url == f["job_url"]).one().status
        check("a closed one is recorded", closed, "closed")
        check("a blocked one is parked with its LinkedIn link", parks, [(g["job_url"], LINKEDIN + "g")])
        check("closed and blocked ones leave the run", [j["title"] for j in jobs], ["e", "h", "i"])
        check("one not reached waits for the next run", "run again" in links.target_for(i)[2], True)
        opened.clear()
        lookup.resolve_via_linkedin([e, h])
        check("next run: only the one that failed, not Easy Apply", opened, [LINKEDIN + "h"])

        opened.clear()
        leads.update({FREEHIRE + "k": EMPLOYER + "k", FREEHIRE + "m": None})
        k, m = job(FREEHIRE + "k", "k", NO_LINK), job(FREEHIRE + "m", "m", NO_LINK)
        lookup.resolve_via_linkedin([k, m])
        check("freehire leads to the employer by now: saved, LinkedIn not opened", (stored(k["job_url"]), opened), (EMPLOYER + "k", []))
        check("freehire doesn't answer: left for the next run", stored(m["job_url"]), NO_LINK)

        clear_missing_link_markers(links.RECHECKABLE_MARKERS, db)
        leads[FREEHIRE + "m"] = LINKEDIN + "m"
        searched.clear()
        links.find_employer_links([dict(m, apply_url=stored(m["job_url"]))])
        check("--recheck-links searches it again", searched, ["m"])
    finally:
        for where, name, old in kept:
            setattr(where, name, old)
        get_engine(db).dispose()
        shutil.rmtree(folder, ignore_errors=True)
    print("\nAll freehire link checks passed.")


if __name__ == "__main__":
    main()
