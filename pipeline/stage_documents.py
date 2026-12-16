"""Stage 6 of find.py: a tailored resume and cover letter for the best recent jobs."""

import config.settings as _settings
from runtime.run_mode import full_auto
from config.settings import MAX_CONSECUTIVE_FAILURES, MAX_DOCS_PER_RUN, MIN_SCORE, STALE_AFTER_DAYS
from still_open.manual_prompts import can_ask
from sheet.file_io import sheet_enabled as csv_enabled, sheet_path
from sheet.job_rows import add_job_row, known_urls
from documents.documents_for_job import make_documents
from runtime.ask import ask as ask_in_run
from runtime.soft_ctrl_c import enable_soft_stop
from runtime.stop_flag import Abandon, reset as reset_stop, stop_requested
from db.apply_queries import applied_urls
from db.job_queries import get_jobs
from documents.naming import job_folder
from views import ui


def generate_documents(min_score: float = MIN_SCORE, max_docs: int = MAX_DOCS_PER_RUN,
                       days: int = STALE_AFTER_DAYS) -> int:
    """Create a tailored resume + cover letter for the best-scoring recent jobs, and log each in the CSV.

    Reads from the database (not just this run), so jobs scored in an earlier or interrupted run still
    get documents. A job already in the applications CSV is skipped. A job that has a folder but no CSV
    row (made before the CSV existed) just gets its row added. Returns how many folders were created.
    """
    ui.step("DOCUMENTS", f"A tailored resume and cover letter for each job scoring {min_score:g}+ "
                                 f"in the last {days} days that has none yet.")
    # Take every qualifying job, drop the ones already handled, THEN apply the cap. Capping the
    # query itself would keep re-selecting the same already-done top jobs.
    jobs = get_jobs(1000, "top", min_score=min_score, days=days, include_zero=False)
    logged = known_urls() | applied_urls()
    jobs = [j for j in jobs if j["job_url"] not in logged]

    rows = 0
    for j in [j for j in jobs if job_folder(j).exists()]:
        rows += add_job_row(j, job_folder(j).name)   # older folder: add its row, mode unknown
    jobs = [j for j in jobs if not job_folder(j).exists()]

    ui.show()
    ui.say("found", f"{len(jobs)} job(s) without documents yet"
           + (f"; making the best {max_docs}" if max_docs and len(jobs) > max_docs else ""))
    jobs = jobs[:max_docs] if max_docs else jobs

    created, failures = 0, 0
    stopped_at = None
    # Bridge lines are reviewed only in bridge mode (create_application decides), only when REVIEW_BRIDGES is on,
    # and only when someone is at the keyboard.
    review = bool(getattr(_settings, "REVIEW_BRIDGES", False)) and can_ask() and not full_auto()
    restore_ctrl_c = enable_soft_stop()   # Ctrl-C now means: finish this job's documents, then stop
    for n, job in enumerate(jobs, start=1):
        if stop_requested():
            stopped_at = n
            break
        ui.show()
        ui.job_head(job["title"], job["company"], job["job_url"])
        try:
            made, added = make_documents(job, review=review, ask=ask_in_run)   # shared with tools.addjob
            created += made
            rows += added
            failures = 0
        except Abandon:   # Ctrl-C at a bridge-line question: nothing was written for this job yet
            stopped_at = n
            break
        except Exception as e:
            failures += 1
            ui.decision("bad", f"failed: {e}")
            if failures >= MAX_CONSECUTIVE_FAILURES:
                ui.decision("bad", "stopped: too many failures in a row. Is Ollama running?")
                break
    restore_ctrl_c()
    reset_stop()
    ui.show()
    if stopped_at:
        ui.decision("warn", f"stopped: Ctrl-C pressed. {len(jobs) - stopped_at + 1} job(s) still have no documents; they are made next run.")
    result = f"{created} folder(s) created"
    if csv_enabled():
        result += f" · {rows} row(s) added to {sheet_path().name}"
    ui.say("result", result)
    if csv_enabled():
        ui.say("csv", str(sheet_path()), "gray")
    return created
