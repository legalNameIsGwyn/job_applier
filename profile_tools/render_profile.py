"""Writing a profile.py: only the settings that differ, each with a comment."""

from settings_tools.editor import literal

_ORDER = ["JOB_FIELD", "JOB_LEVEL", "SCORING_FOCUS", "SEARCH_TERMS", "LOCATION", "MAX_MIN_YEARS", "MIN_SCORE", "DEFAULT_MODEL_WEIGHT", "COMMON_TERMS",
          "SCORING_PROMPT", "TAILOR_PROMPT"]
_COMMENTS = {
    "JOB_FIELD": "the kind of job, as it reads in a sentence; fills {field} in the shared prompts",
    "JOB_LEVEL": "entry-level or mid-level; fills {level} in the shared prompts",
    "SCORING_FOCUS": "what the scorer should weigh for this field (empty = the text for JOB_LEVEL)",
    "SEARCH_TERMS": "what to search for (every term runs on every site)",
    "LOCATION": "where to search",
    "MAX_MIN_YEARS": "skip a posting only if EVERY experience requirement asks for more years than this",
    "MIN_SCORE": "one cutoff: documents are made, jobs are listed and applications offered at this score",
    "DEFAULT_MODEL_WEIGHT": "share of the score that comes from the model (the rest is keyword matching)",
    "COMMON_TERMS": "terms postings in this field often ask for (used for the keyword score and the gaps list)",
    "SCORING_PROMPT": "how the model scores a job against your resume (keep the {placeholders})",
    "TAILOR_PROMPT": "how the model tailors your resume summary and skills (keep the {placeholders})",
}


def render_profile(name: str, summary: str, extends: str | None, values: dict) -> str:
    lines = [f'"""Profile {name}: {summary}.', "",
             "Only settings that differ from the shared defaults are listed. Edit freely, then run:",
             f"  python -m tools.profile check {name}",
             f"  python -m tools.profile show {name}",
             'To change something not listed here, copy its line from profiles/_generic/profile.py.', '"""', ""]
    if extends:
        lines += [f"EXTENDS = {extends!r}   # settings not listed below come from this profile", ""]
    keys = [k for k in _ORDER if k in values] + [k for k in values if k not in _ORDER]
    for key in keys:
        lines.append(f"# {_COMMENTS.get(key, key.lower().replace('_', ' '))}")
        lines.append(f"{key} = {literal(values[key])}")
        lines.append("")
    return "\n".join(lines)
