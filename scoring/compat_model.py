"""The detailed compatibility check: one extra model call that lists what a posting asks for.

The model only READS THE POSTING and lists its requirements (required or preferred). It never sees your resume; the
comparison is plain code in scoring/compat_math.py. Only for jobs at or above MIN_SCORE (switch it off with
COMPAT_DETAIL = False).
"""

from config.prompts import COMPAT_PROMPT
from config.settings import COMPAT_DETAIL, DESCRIPTION_CHARS_SCORING, MIN_SCORE, SCORING_TEMPERATURE
from console.lines import tag
from llm.ollama_client import ask_json
from llm.prompt_template import fill_prompt
from scoring.compat_math import clean_requirements, detailed_result, judge_all, KINDS, MAX_REQUIREMENTS, rough_pct
from scoring.resume_loader import load_resume

COMPAT_SCHEMA = {
    "type": "object",
    "properties": {
        "requirements": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "kind": {"type": "string", "enum": list(KINDS)},
                    "required": {"type": "boolean"},
                },
                "required": ["text", "kind", "required"],
            },
        }
    },
    "required": ["requirements"],
}


def _ask_model(prompt: str) -> dict:
    return ask_json(prompt, COMPAT_SCHEMA, SCORING_TEMPERATURE)


def detailed(job: dict, resume: dict | None = None, ask=None) -> dict | None:
    """The detailed check for one job. `ask(prompt) -> dict` is the model call (a stand-in in tests)."""
    prompt = fill_prompt("COMPAT_PROMPT", COMPAT_PROMPT, "config/prompts.py",
                         job_title=job.get("title", ""), company=job.get("company", ""),
                         description=(job.get("description") or "")[:DESCRIPTION_CHARS_SCORING],
                         max_requirements=MAX_REQUIREMENTS)
    return detailed_result(judge_all(clean_requirements((ask or _ask_model)(prompt)), resume or load_resume()))


def compute(job: dict, score: dict, final_score: float, resume: dict | None = None, ask=None) -> dict:
    """Everything save_job(compat=...) needs. All four keys are always present, so a re-score replaces old values.

    job:         title, company, description
    score:       the scorer's result (matched_skills, gaps)
    final_score: the calibrated 0-10 score; jobs below MIN_SCORE get only the rough percentage
    """
    out = {"pct": None, "detail_pct": None, "missing": [], "capped": False}
    if final_score <= 0:    # auto-rejected or failed: nothing to measure
        return out
    out["pct"] = rough_pct(score.get("matched_skills"), score.get("gaps"))
    if COMPAT_DETAIL and final_score >= MIN_SCORE:
        try:
            result = detailed(job, resume, ask)
            if result:
                out.update(result)
        except Exception as e:   # the extra check must never cost a job its score
            tag("COMPAT", f"Detailed check skipped for '{job.get('title', '')[:40]}': {e}")
    return out
