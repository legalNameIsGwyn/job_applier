"""Scoring jobs again that are already in the database.  python -m tools.rescore  and  apply.py --parked  use it.

Each job is saved as soon as it is scored. If the model fails on a job that already had a score, the old one is kept.
"""

from config.settings import DB_PATH, MAX_CONSECUTIVE_FAILURES
from db.active_profile import active_profile_name
from db.calibrations import load_calibration
from db.rescore_queries import jobs_for_rescore
from db.writes import FAILED_SCORE, init_db, save_job
from filtering.title_company import filter_reason
from llm.ollama_client import MODEL
from scoring.calibration import blend
from scoring.compat_model import compute as compute_compat
from scoring.keyword_score import keyword_score
from scoring.model_score import score_job
from views import ui


def get_targets(failed_only=False, include_filtered=False, url=None, limit=None, include_unscored=False,
                db_path=DB_PATH):
    """Jobs to re-score, as dicts, oldest first. Jobs with no description are left out."""
    return jobs_for_rescore(failed_only, include_filtered, url, limit, include_unscored, db_path)


def rescore(failed_only=False, include_filtered=False, url=None, limit=None, assume_yes=False,
            include_unscored=False, db_path=DB_PATH) -> dict:
    """Re-score the selected jobs. Returns counts: updated, filtered, failed."""
    init_db(db_path)
    jobs = get_targets(failed_only, include_filtered, url, limit, include_unscored, db_path)
    if not jobs:
        ui.tag("RESCORE", "No matching jobs with a description.")
        return {"updated": 0, "filtered": 0, "failed": 0}
 
    ui.tag("RESCORE", f"Profile '{active_profile_name()}': {len(jobs)} job(s) to re-score with model '{MODEL}'.")
    if not assume_yes and not ui.confirm("Continue?"):
        ui.tag("RESCORE", "Cancelled.")
        return {"updated": 0, "filtered": 0, "failed": 0}
 
    cal = load_calibration(db_path)   # read once, not once per job
    updated = filtered = failed = streak = 0
    changes = []  # (old, new, title, company)
    for i, job in enumerate(jobs, start=1):
        label = f"{job['title'][:50]} - {job['company'][:25]}"
 
        reason = filter_reason(job["title"], job["company"], job["description"], job.get("salary"))
        if reason:
            ui.tag("RESCORE", f"{i}/{len(jobs)} FILTERED  {label}: {reason}")
            save_job(job, {"match_score": 0.0, "matched_skills": [], "gaps": [reason]},
                     db_path=db_path, status="filtered", model_score=0.0)
            filtered += 1
            continue
 
        old = job["match_score"]   # None for a job this profile has never scored
        try:
            score = score_job(job["title"], job["company"], job["location"], job["description"])
            model = score["match_score"]
            kw = keyword_score(job["title"], job["description"])
            new = blend(model, kw, cal)
            new_score = {**score, "match_score": new}
            save_job(job, new_score, db_path=db_path, model_score=model, keyword_score=kw,
                     compat=compute_compat(job, new_score, new))
            streak = 0
            updated += 1
            changes.append((old, new, job["title"], job["company"]))
            before = "new" if old is None else "failed" if old == FAILED_SCORE else f"{old:g}"
            ui.tag("RESCORE", f"{i}/{len(jobs)} {before} -> {new:g}  (model {model:g}, keywords {kw:g})  {label}")
        except Exception as e:
            failed += 1
            streak += 1
            ui.tag("RESCORE", f"{i}/{len(jobs)} FAILED, old score kept  {label}: {e}")
            if streak >= MAX_CONSECUTIVE_FAILURES:
                ui.tag("RESCORE", f"{MAX_CONSECUTIVE_FAILURES} failures in a row. Is Ollama running and "
                         f"is '{MODEL}' pulled? Stopping; progress so far is saved.")
                break
 
    scored_before = [c for c in changes if c[0] is not None and c[0] != FAILED_SCORE]
    ui.show()
    ui.tag("RESCORE", f"Updated {updated}, newly filtered {filtered}, failed {failed}.")
    if scored_before:
        avg = sum(c[1] - c[0] for c in scored_before) / len(scored_before)
        ui.tag("RESCORE", f"Average change in score: {avg:+.2f}")
        ui.tag("RESCORE", "Biggest moves:")
        for old, new, title, company in sorted(scored_before, key=lambda c: abs(c[1] - c[0]), reverse=True)[:5]:
            ui.show(f"   {old:g} -> {new:g}  {title[:45]} - {company[:25]}")
    return {"updated": updated, "filtered": filtered, "failed": failed}
