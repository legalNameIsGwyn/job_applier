"""Stage 4 of find.py: filter on the full text, skip duplicates, score each job and save it at once."""

from dataclasses import dataclass

from config.settings import MAX_CONSECUTIVE_FAILURES
from filtering.hard_blockers import drop_reason
from jobinfo.duplicates import duplicate_gap, load_known
from filtering.title_company import filter_reason
from filtering.applicant_limit import applicant_limit_reason
from scoring.score_one_job import score_and_blend
from filtering.hard_blockers import blocked_reason
from llm.ollama_client import MODEL
from runtime.soft_ctrl_c import enable_soft_stop
from runtime.stop_flag import reset as reset_stop, stop_requested
from db.calibrations import load_calibration
from db.writes import FAILED_SCORE, save_job
from documents.modes import choose_mode
from pipeline.rows import compat_text, job_from_row, save_blocked, save_filtered, short_reason
from views import ui


def applicant_reason(row, job: dict) -> str | None:
    """Reason to skip a LinkedIn job for having too many applicants (None = keep it)."""
    return applicant_limit_reason(job["job_url"], row.get("applicants"))


@dataclass
class ScoringResult:
    """What the scoring stage did."""
    results: list        # (final score, job) for every job that got a score
    filtered: int        # removed by a rule that needs the description, or by a hard blocker
    duplicates: int      # the same posting listed again
    model_down: bool     # too many model failures in a row


def score_jobs(todo, doc_min_score: float) -> ScoringResult:
    """Stage 4: filter on the full text, then score. Each job is saved right after it is scored."""
    ui.step("SCORING",
            "Suitability is how well you fit this kind of job for your profile, out of 10. "
            "Compatibility is the share of the posting's listed requirements your resume meets.")
    results = []
    consecutive_failures = 0
    known = load_known()      # jobs already scored, to spot the same posting listed again
    cal = load_calibration()  # read once, not once per job
    duplicates = filtered = 0
    stopped = False
    model_down = False
    restore_ctrl_c = enable_soft_stop()   # Ctrl-C now means: finish this job, then stop scoring

    for _, row in todo.iterrows():
        if stop_requested():
            stopped = True
            break
        job = job_from_row(row)
        ui.show()                   # <-- delete this line to remove the blank line between jobs
        ui.job_head(job["title"], job["company"], job["job_url"])

        ui.tag("FILTER", f"Checking job: {job['title']}")
        blocker = blocked_reason(job["title"], job["description"])
        reason = blocker or applicant_reason(row, job) or filter_reason(job["title"], job["company"], job["description"], job.get("salary"))
        if reason:
            ui.tag("FILTER", f"Removed: {short_reason(reason)}", "bad")
            (save_blocked if blocker else save_filtered)(job, reason)
            filtered += 1
            continue
        ui.tag("FILTER", "Accepted: no blockers or filter rules matched", "ok")

        original = known.duplicate_of(job)
        if original:
            ui.decision("skip", f"skipped: duplicate of {original['company'][:25]}")
            save_job(job, {"match_score": 0.0, "matched_skills": [], "gaps": duplicate_gap(original)},
                     status="duplicate", model_score=0.0, duplicate_of=original["job_url"])
            duplicates += 1
            continue

        try:
            # Final score = model score blended with the keyword score, tuned by rating.py (shared with tools.addjob)
            score, model_score, keyword, compat = score_and_blend(job, cal)
            consecutive_failures = 0
        except Exception as e:
            ui.decision("bad", f"failed: scoring error ({e})")
            score = {"match_score": FAILED_SCORE, "matched_skills": [], "gaps": ["scoring failed"]}
            model_score = keyword = compat = None
            consecutive_failures += 1

        late = drop_reason(compat)   # a hard blocker only the detailed check could see
        if late:
            ui.tag("FILTER", f"Removed: {short_reason(late)}", "bad")
            save_blocked(job, late)
            filtered += 1
            continue
        
        save_job(job, score, model_score=model_score, keyword_score=keyword, compat=compat)

        if score["match_score"] >= 0:
            final = score["match_score"]
            if final <= 0:
                why = (score.get("gaps") or ["scored 0"])[0]
                ui.decision("bad", f"rejected: {why}")
            else:
                text = f"scored: suitability {final:g}/10 · compatibility {compat_text(compat)}"
                if final >= doc_min_score:
                    mode = choose_mode({"compat_pct": (compat or {}).get("pct"),
                                        "compat_detail_pct": (compat or {}).get("detail_pct")})[0]
                    ui.decision("ok", f"{text} · {mode} documents")
                else:
                    ui.decision("skip", f"{text} · below your minimum of {doc_min_score:g}")
            results.append((final, job))
            known.add(job)

        if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
            ui.show()
            ui.decision("bad", f"stopped: {MAX_CONSECUTIVE_FAILURES} failures in a row. Is Ollama running "
                               f"and is '{MODEL}' pulled? Progress so far is saved.")
            model_down = True
            break

    restore_ctrl_c()
    reset_stop()
    if stopped:
        ui.show()
        ui.decision("warn", "stopped: Ctrl-C pressed. Jobs scored so far are saved; the rest are retried next run.")
    return ScoringResult(results, filtered, duplicates, model_down)
