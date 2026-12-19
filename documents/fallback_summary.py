"""Your own summaries: what the resume says when the model doesn't write the summary (boilerplate mode) or its version
fails a check. The model also sees the chosen one as your summary while it writes.

"summary" in resume.json is the default. To add another for some kinds of job, add one entry to "summary_fallbacks";
no code changes are needed:

    "summary_fallbacks": [
      {"name": "it_support", "titles": ["help desk", "IT support"], "summary": "Two or three true sentences."}
    ]

An entry is used when the job title contains any of its "titles" (whole words, any capitalization). The first entry
that matches wins. Check them with  python -m tools.profile check NAME.
"""

import re

DEFAULT = "default"


def _titles(entry: dict) -> list[str]:
    titles = entry.get("titles")
    return [t.strip() for t in titles if isinstance(t, str) and t.strip()] if isinstance(titles, list) else []


def _text(entry: dict, key: str) -> str:
    value = entry.get(key)
    return value.strip() if isinstance(value, str) else ""


def choose_summary(title: str, resume: dict) -> tuple[str, str]:
    """(name, summary) of your own summary for this job title. Unusable entries are skipped."""
    entries = resume.get("summary_fallbacks")
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or not _text(entry, "summary"):
            continue
        if any(re.search(rf"(?<!\w){re.escape(t)}(?!\w)", title or "", re.I) for t in _titles(entry)):
            return _text(entry, "name") or _titles(entry)[0], _text(entry, "summary")
    return DEFAULT, resume.get("summary", "")


def fallback_problems(resume: dict) -> list[str]:
    """What is wrong with "summary_fallbacks", for tools.profile check."""
    entries = resume.get("summary_fallbacks")
    if entries is None:
        return []
    if not isinstance(entries, list):
        return ['"summary_fallbacks" must be a list of {"name", "titles", "summary"} entries']
    out, names = [], set()
    for number, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            out.append(f"entry {number} must look like {{\"name\", \"titles\", \"summary\"}}")
            continue
        name = _text(entry, "name")
        label = f"'{name}'" if name else f"entry {number}"
        if not name:
            out.append(f"{label} has no \"name\"")
        elif name in names or name == DEFAULT:
            out.append(f"{label}: the name is already used")
        names.add(name)
        if not _titles(entry):
            out.append(f"{label} has no \"titles\" list, so it is never used")
        if not _text(entry, "summary"):
            out.append(f"{label} has no \"summary\"")
    return out
