"""The real services behind the add-a-job steps (intake/pipeline.py): the web, the database, the model, the terminal and
apply_jobs.py. Heavy modules are imported inside the methods, so `--check` and `--read-only` stay light."""

import subprocess
import sys

import config.settings as settings
from intake import identify as _identify
from intake.report import show_posting


def _short(reason: str) -> str:
    """'Filtered: blocked title ('Senior')' -> "blocked title ('Senior')"."""
    reason = reason[len("Filtered: "):] if reason.startswith("Filtered: ") else reason
    return reason.replace(" (auto-rejected)", "")


class Services:
    def __init__(self):
        from db.repo import init_db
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
        from db.queries import job_state
        return job_state(url)

    def save(self, job, score, model, keyword, compat):
        from db.repo import save_job
        save_job(job, score, model_score=model, keyword_score=keyword, compat=compat)

    def save_closed(self, job):
        from db.repo import save_job
        save_job({**job, "description": ""},
                 {"match_score": 0.0, "matched_skills": [], "gaps": ["Posting is closed (auto-rejected)"]},
                 status="closed", model_score=0.0)

    def skip(self, url, note):
        from db.repo import record_application
        record_application(url, "skipped", note=note[:500])

    def park(self, url, reason, detail):
        from db.repo import record_parked
        record_parked(url, reason, detail)

    # ---- scoring, filters, duplicates
    def score(self, job):
        """The same steps main.py runs for each job: model score, blended with keywords, then the detailed check."""
        from core.calibration import blend, keyword_score
        from core.compat import compute
        from core.scorer import score_job
        from db.calibrations import load_calibration
        result = score_job(job["title"], job["company"], job["location"], job["description"])
        model = result["match_score"]
        keyword = keyword_score(job["title"], job["description"])
        result = {**result, "match_score": blend(model, keyword, load_calibration())}
        return result, model, keyword, compute(job, result, result["match_score"])

    def compat_text(self, compat):
        pct = (compat or {}).get("detail_pct")
        if pct is None:
            pct = (compat or {}).get("pct")
        return "n/a" if pct is None else f"{pct:g}%"

    def filter_reasons(self, job, applicants):
        from core.filters import filter_reason
        from core.scorer import blocked_reason
        found = []
        for reason in (blocked_reason(job["title"], job["description"]),
                       filter_reason(job["title"], job["company"], job["description"])):
            if reason:
                found.append(_short(reason))
        limit = getattr(settings, "MAX_APPLICANTS", None)
        if limit is not None and applicants is not None and applicants > limit:
            found.append(f"{applicants} applicants (limit {limit})")
        return found

    def late_reason(self, compat):
        from core.compat import drop_reason
        reason = drop_reason(compat)
        return _short(reason) if reason else None

    def min_score(self):
        return float(settings.MIN_SCORE)

    def duplicate_of(self, job):
        from core.dedupe import is_duplicate, load_known, title_key
        known = load_known()
        return next((k for k in known.by_title.get(title_key(job["title"]), [])
                     if k.get("job_url") != job["job_url"] and is_duplicate(job, k)), None)

    # ---- documents
    def docs(self, row):
        """(folder name, whether it was just made). Same steps as main.generate_documents, for one job."""
        from core.csv_log import log_job
        from documents.application_maker import choose_mode, create_application, job_folder
        folder = job_folder(row)
        if folder.exists():
            log_job(row, folder.name)   # adds its sheet row if it has none
            return folder.name, False
        review = bool(getattr(settings, "REVIEW_BRIDGES", False))
        made = create_application(row, review=review)
        if made:
            log_job(row, folder.name, choose_mode(row)[0])
        return folder.name, bool(made)

    # ---- the terminal and apply_jobs.py
    def confirm(self, prompt):
        from applying.notify import ping
        ping()   # a question is waiting for you
        try:
            return input(prompt).strip().lower().startswith("y")
        except (EOFError, KeyboardInterrupt):
            return False

    def handoff(self, url, mode, profile):
        """Run apply_jobs.py for this one job. semi = --url --submit (you answer, then confirm Submit);
        auto = --url --full-auto (nothing asked; SUBMIT_MODE decides)."""
        cmd = [sys.executable, str(settings.PROJECT_DIR / "apply_jobs.py"), "--url", url,
               "--submit" if mode == "semi" else "--full-auto"]
        if profile:
            cmd += ["--profile", profile]
        return subprocess.call(cmd, cwd=str(settings.PROJECT_DIR))
