"""Short flags worth knowing before you rate or apply: remote or on-site, years, degree, and NOTE_PATTERNS."""

import re

from config.job_notes import NOTE_PATTERNS
from filtering.years_of_experience import min_years_required


def special_notes(title: str, location: str, description: str) -> list[str]:
    """Short flags worth knowing before you rate or apply."""
    text = f"{title}\n{location}\n{description or ''}"
    notes = []

    setup = [name for name, pattern in (("Remote", r"\bremote\b"), ("Hybrid", r"\bhybrid\b"),
                                       ("On-site", r"\bon[- ]?site\b|\bin[- ]office\b|\bin[- ]person\b"))
             if re.search(pattern, text, re.I)]
    if setup:
        notes.append("Work setup mentioned: " + " / ".join(setup))

    years = min_years_required(description or "")
    if years:
        notes.append(f"Asks for {years}+ year(s) of experience")

    degree = re.search(r"\b(bachelor'?s?|master'?s?|ph\.?d|associate'?s?) (degree|of science|of arts)|\bB\.?S\.?\b(?= (in|or))", text, re.I)
    if degree:
        notes.append(f"Mentions a degree: {degree.group(0).strip()}")

    for label, pattern in NOTE_PATTERNS:
        if re.search(pattern, text, re.I):
            notes.append(label)
    return notes
