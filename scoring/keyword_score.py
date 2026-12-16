"""A 0-10 score from keywords alone: which of your real skills a posting mentions, and which common terms it asks
for that you don't have.

ATS software and AI screeners look for the posting's own terms, so the documents use the same lists: your matching skills
come first in the resume and are used in the letter. Nothing is ever added to the resume from here.
SKILL_ALIASES and COMMON_TERMS are edited in config/keywords.py.
"""

import re

import config.keywords as _keywords
from config.keywords import COMMON_TERMS, SKILL_ALIASES
from scoring.resume_loader import load_resume

# ATS software and AI screeners look for the posting's own terms. This finds which
# of YOUR real skills the posting mentions (so they can be listed first and used in
# the letter) and which common terms it asks for that you don't have. Nothing is ever
# added to the resume from here; it only reorders and reports.

# SKILL_ALIASES and COMMON_TERMS are edited in config/keywords.py


# Terms that are also ordinary English words ("go above and beyond", "swift response"). They only
# count when written exactly as given. Add more in config/keywords.py (CASE_SENSITIVE_TERMS).
CASE_SENSITIVE_TERMS = set(getattr(_keywords, "CASE_SENSITIVE_TERMS", ("Go", "Swift")))


def _term_regex(term: str) -> re.Pattern:
    flags = 0 if term in CASE_SENSITIVE_TERMS else re.I
    return re.compile(r"(?<![A-Za-z0-9+#.])" + re.escape(term) + r"(?![A-Za-z0-9+#])", flags)


def matched_skills(job_text: str, skills: list[str]) -> list[str]:
    """Resume skills the posting mentions, most-mentioned first (ties: earliest in the posting)."""
    hits = []
    for skill in skills:
        starts = set()  # unique positions, so a skill that equals its own alias isn't counted twice
        for term in [skill] + SKILL_ALIASES.get(skill, []):
            starts.update(m.start() for m in _term_regex(term).finditer(job_text))
        if starts:
            hits.append((-len(starts), min(starts), skill))
    return [s for _, _, s in sorted(hits)]


def missing_terms(job_text: str, resume: dict) -> list[str]:
    """Common terms the posting uses that no skill, alias or project on the resume covers."""
    have = " ".join(resume.get("skills", []) + [t for p in resume.get("projects", []) for t in p.get("skills", [])])
    return [t for t in COMMON_TERMS if _term_regex(t).search(job_text) and not _term_regex(t).search(have)]


def keyword_score(title: str, description: str, resume: dict | None = None) -> float:
    """0-10 score from how many of your real skills the posting mentions.

    h = skills of yours the posting mentions, m = common terms it asks for that you
    don't have. score = 10 * h / (h + m + 2); the +2 stops a posting with one or two
    keywords from scoring extremely high or low.
    """
    resume = resume or load_resume()
    text = f"{title}\n{description or ''}"
    h = len(matched_skills(text, resume.get("skills", [])))
    m = len(missing_terms(text, resume))
    return round(10 * h / (h + m + 2), 1)
