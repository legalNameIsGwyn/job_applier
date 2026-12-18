"""The scoring of one job, the same for find.py (scrape) and tools.addjob (one link), so the two can't drift apart.
If you change how jobs are scored, change it here.
"""

from scoring.calibration import blend
from scoring.compat_model import compute
from scoring.keyword_score import keyword_score
from scoring.model_score import score_job


def score_and_blend(job: dict, cal) -> tuple[dict, float, float, dict | None]:
    """(score, model score, keyword score, compat). The score's match_score is the final one: the model's, blended with
    the keyword score and tuned by your ratings (cal = db.calibrations.load_calibration()). Raises when the model fails."""
    score = score_job(job["title"], job["company"], job["location"], job["description"], job.get("search_location"))
    model = score["match_score"]
    keyword = keyword_score(job["title"], job["description"])
    score = {**score, "match_score": blend(model, keyword, cal)}
    return score, model, keyword, compute(job, score, score["match_score"])
