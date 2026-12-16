"""Your resume (resume.json of the active profile), and the short version of it that goes into prompts."""

import functools
import json
import re

from config.settings import RESUME_FILE


@functools.lru_cache(maxsize=1)
def load_resume() -> dict:
    """Load resume data from JSON file (cached after the first read)."""
    with open(RESUME_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def resume_facts(resume: dict, extras: bool = False) -> str:
    """Compact, duplicate-free view of the resume for prompts (and for number checking).

    extras adds `interests` and `transferable_experience`, which only bridge mode uses.
    """
    facts = {
        "summary": resume.get("summary", ""),
        "work_authorization": resume.get("work_authorization", ""),
        "availability": resume.get("availability", ""),
        "skills": resume.get("skills", []),
        "experience": [
            {
                "role": e.get("role"),
                "company": e.get("company"),
                "years": e.get("years"),
                "details": e.get("bullets") or sentences(e.get("description", "")),
            }
            for e in resume.get("experience", [])
        ],
        "projects": [
            {
                "name": p["name"],
                "details": p.get("bullets") or [p.get("description", "")],
                "tech": p.get("skills", []),
            }
            for p in resume.get("projects", [])
        ],
        "certifications": [{"name": c["name"], "date": c.get("date")} for c in resume.get("certifications", [])],
        "education": resume.get("education", []),
    }
    if extras:
        facts["interests"] = resume.get("interests", [])
        facts["transferable_experience"] = resume.get("transferable_experience", [])
    return json.dumps({k: v for k, v in facts.items() if v}, indent=1)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=\.)\s+", text.strip()) if s.strip()]
