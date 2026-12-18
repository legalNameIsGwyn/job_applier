"""The model's score: how well a posting fits your resume, 0 to 10, with matched skills and gaps.

The model and timeouts are set in config/settings.py and the prompt in config/prompts.py. A posting that a hard blocker
rejects (filtering/hard_blockers.py) scores 0 without asking the model.
"""

from config.prompts import LEVEL_FOCUS, SCORE_NOTES, SCORING_FOCUS, SCORING_PROMPT
from config.settings import DESCRIPTION_CHARS_SCORING, JOB_FIELD, JOB_LEVEL, SCORING_TEMPERATURE
from filtering.hard_blockers import blocked_reason
from llm.ollama_client import ask_json
from llm.prompt_template import fill_prompt
from scoring.resume_loader import contact_for, load_resume

def field_values() -> dict:
    """{field} {level} {focus} {score_note} for SCORING_PROMPT, from JOB_FIELD, JOB_LEVEL and SCORING_FOCUS."""
    level = JOB_LEVEL if JOB_LEVEL in LEVEL_FOCUS else "entry-level"
    focus = SCORING_FOCUS.strip() or LEVEL_FOCUS[level].format(field=JOB_FIELD)
    return {"field": JOB_FIELD, "level": JOB_LEVEL, "focus": focus, "score_note": SCORE_NOTES.get(level, "")}


SCORE_SCHEMA = {
    "type": "object",
    "properties": {
        "match_score": {"type": "number"},
        "matched_skills": {"type": "array", "items": {"type": "string"}},
        "gaps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["match_score", "matched_skills", "gaps"],
}


def normalize_score(raw: dict, default: float = 5) -> dict:
    """Always return match_score / matched_skills / gaps, whatever the model sent."""

    def as_list(v):
        if isinstance(v, list):
            return [str(x) for x in v]
        return [str(v)] if v else []

    try:
        score = float(raw.get("match_score", raw.get("score", default)))
    except (TypeError, ValueError):
        score = default

    return {
        "match_score": max(0.0, min(10.0, score)),
        "matched_skills": as_list(raw.get("matched_skills", raw.get("skills", []))),
        "gaps": as_list(raw.get("gaps", raw.get("key_gaps", []))),
    }


def score_job(job_title: str, company: str, location: str, description: str, search_location: str | None = None) -> dict:
    """Score a job against the resume using Ollama.

    Returns: {"match_score": 0-10, "matched_skills": [...], "gaps": [...]}

    Raises if the model response can't be parsed, so the caller can record the
    failure instead of storing a made-up score.
    """
    description = description or ""

    reason = blocked_reason(job_title, description)
    if reason:
        return {"match_score": 0.0, "matched_skills": [], "gaps": [reason]}

    resume = load_resume()
    experience = resume.get("experience", [])
    experience_lines = "\n".join(
        f"    * {e.get('role', '')} at {e.get('company', '')} ({e.get('years', '')}): "
        f"{e.get('description', '')}"
        for e in experience
    )

    prompt = fill_prompt(
        "SCORING_PROMPT", SCORING_PROMPT, "config/prompts.py",
        name=resume.get("name", ""),
        location=contact_for(resume, search_location).get("location") or "Remote",   # where you'd apply from
        skills=", ".join(resume.get("skills", [])),
        n_roles=len(experience),
        experience_lines=experience_lines,
        job_title=job_title,
        company=company,
        job_location=location,
        description=description[:DESCRIPTION_CHARS_SCORING],
        **field_values(),
    )
    raw = ask_json(prompt, SCORE_SCHEMA, SCORING_TEMPERATURE)
    if "match_score" not in raw and "score" not in raw:
        raise ValueError(f"model response had no score: {raw!r}")

    return normalize_score(raw)
