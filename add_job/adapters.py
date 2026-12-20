"""The real services behind the add-a-job steps (add_job/steps.py): the web, the database, the model, the terminal and
apply.py. Heavy modules are imported inside the methods, so `--check` and `--read-only` stay light."""

import subprocess
import sys

import config.settings as settings
from add_job.identify_link import identify as _identify
from add_job.report import show_posting
from views import ui


def _short(reason: str) -> str:
    """'Filtered: blocked title ('Senior')' -> "blocked title ('Senior')"."""
    reason = reason[len("Filtered: "):] if reason.startswith("Filtered: ") else reason
    return reason.replace(" (auto-rejected)", "")


class Services:
    def __init__(self, database: bool = True):
        """database=False: only reading a posting, so the database isn't opened."""
        if database:
            from db.writes import init_db
            init_db()

    # ---- the link and the page
    def identify(self, raw):
        return _identify(raw)

    def read(self, source, url):
        posting = source.fetch(url)
        for name in posting.missing():
            posting.notes.append(f"no {name} found on the page")
        return posting

    def show(self, posting):
        show_posting(posting)

    # ---- the database
    def state(self, url):
        from db.job_queries import job_state
        return job_state(url)

    def save(self, job, score, model, keyword, compat):
        from db.writes import save_job
        save_job(job, score, model_score=model, keyword_score=keyword, compat=compat)

    def save_closed(self, job):
        from db.writes import save_job
        save_job({**job, "description": ""},
                 {"match_score": 0.0, "matched_skills": [], "gaps": ["Posting is closed (auto-rejected)"]},
                 status="closed", model_score=0.0)

    def skip(self, url, note):
        from db.writes import record_application
        record_application(url, "skipped", note=note[:500])

    def park(self, url, reason, detail):
        from db.writes import record_parked
        record_parked(url, reason, detail)

    # ---- scoring, filters, duplicates
    def score(self, job):
        """The same steps find.py runs for each job (scoring/score_one_job.py): model score, blended with keywords, then the detailed check."""
        from scoring.score_one_job import score_and_blend
        from db.calibrations import load_calibration
        return score_and_blend(job, load_calibration())

    def compat_text(self, compat):
        pct = (compat or {}).get("detail_pct")
        if pct is None:
            pct = (compat or {}).get("pct")
        return "n/a" if pct is None else f"{pct:g}%"

    def filter_reasons(self, job, posting):
        """What your rules say about this job. posting is what was just read from the page (None for a saved job)."""
        from filtering.title_company import filter_reason
        from filtering.applicant_limit import applicant_limit_reason
        from filtering.hard_blockers import blocked_reason
        found = []
        for reason in (blocked_reason(job["title"], job["description"]),
                       filter_reason(job["title"], job["company"], job["description"], job.get("salary"))):
            if reason:
                found.append(_short(reason))
        if posting is not None:   # the applicant count only comes from a page we just read
            reason = applicant_limit_reason(job["job_url"], posting.applicants)
            if reason:
                found.append(reason)
        return found

    def late_reason(self, compat):
        from filtering.hard_blockers import drop_reason
        reason = drop_reason(compat)
        return _short(reason) if reason else None

    def min_score(self):
        return float(settings.MIN_SCORE)

    def duplicate_of(self, job):
        from jobinfo.duplicates import is_duplicate, load_known, title_key
        known = load_known()
        return next((k for k in known.by_title.get(title_key(job["title"]), [])
                     if k.get("job_url") != job["job_url"] and is_duplicate(job, k)), None)

    # ---- documents
    def docs(self, row):
        """(folder name, whether it was just made). The same step find.py runs for each job."""
        from documents.documents_for_job import make_documents
        from documents.naming import job_folder
        review = bool(getattr(settings, "REVIEW_BRIDGES", False))
        made, _rows = make_documents(row, review=review)
        return job_folder(row).name, made

    # ---- the terminal and apply.py
    def confirm(self, prompt):
        from applying.run.notify import ping
        ping()   # a question is waiting for you
        try:
            return ui.ask(prompt).strip().lower().startswith("y")
        except (EOFError, KeyboardInterrupt):
            return False

    def handoff(self, url, mode, profile):
        """Run apply.py for this one job. semi = --url --submit (you answer, then confirm Submit);
        auto = --url --full-auto (nothing asked; SUBMIT_MODE decides)."""
        cmd = [sys.executable, str(settings.PROJECT_DIR / "apply.py"), "--url", url,
               "--submit" if mode == "semi" else "--full-auto"]
        if profile:
            cmd += ["--profile", profile]
        return subprocess.call(cmd, cwd=str(settings.PROJECT_DIR))
