"""Hard blockers: a clearance or citizenship you don't have. They reject a job outright.

blocked_reason  reads the posting's text (BLOCKER_PATTERNS in config/filter_rules.py), before any model is asked
drop_reason     reads the result of the detailed compatibility check (DROP_ON_MISSING_KINDS in config/settings.py)

Both reasons end in "(auto-rejected)", because the ratings and calibration tools look for it.
"""

import re

from config.filter_rules import BLOCKER_PATTERNS, NO_BLOCKER_PATTERN
from config.settings import DROP_ON_MISSING_KINDS

_OPEN_TO_GREEN_CARD = re.compile(r"permanent resident|green card|lawfully admitted", re.I)
_NEGATED_BEFORE = re.compile(r"\b(not|no|cannot|unable|without)\b[^.\n]{0,25}$", re.I)
_NEGATED_AFTER = re.compile(
    r"^s?\s*(holders?\s+|applicants?\s+|candidates?\s+)?(will not|won't|cannot|can't|are not|aren't|do not|does not|not be|not eligible)", re.I)


def _open_to_green_card(text: str, start: int, end: int) -> bool:
    """'U.S. citizen or permanent resident' (same line, close by) is open to a green card holder."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    line_end = len(text) if line_end < 0 else line_end
    near = text[max(line_start, start - 60): min(line_end, end + 80)]
    found = _OPEN_TO_GREEN_CARD.search(near)
    return bool(found) and not (_NEGATED_BEFORE.search(near[:found.start()]) or _NEGATED_AFTER.match(near[found.end():]))


def blocked_reason(title: str, description: str) -> str | None:
    """Return a reason if the posting needs a clearance / US citizenship, else None.

    The reason quotes the words that matched, e.g. 'Requires a security clearance ("Secret clearance") (auto-rejected)'.
    """
    raw = f"{title}\n{description}"
    text = raw.lower()
    no_clearance = re.search(NO_BLOCKER_PATTERN, text)
    for pattern in BLOCKER_PATTERNS:
        citizenship = "citizen" in pattern
        if no_clearance and not citizenship:
            continue    # "no clearance required" cancels clearance rules only, never citizenship
        for m in re.finditer(pattern, text):
            if re.match(r"[^.\n]{0,40}?:\s*(no|false|n/?a)\b", text[m.end():m.end() + 50]):
                continue    # "US Citizenship Required for this Position: No"
            if citizenship and _open_to_green_card(text, m.start(), m.end()):
                continue
            phrase = " ".join(raw[m.start():m.end()].split())[:40]
            what = "U.S. citizenship" if citizenship else "a security clearance"
            return f'Requires {what} ("{phrase}") (auto-rejected)'
    return None


def drop_reason(compat: dict | None, kinds=None) -> str | None:
    """Why a job should be dropped after the detailed check, or None to keep it.

    A required item whose kind is in DROP_ON_MISSING_KINDS (clearance by default) that you don't have drops the job.
    The text keeps "(auto-rejected)" because the ratings and calibration tools look for it.
    """
    kinds = DROP_ON_MISSING_KINDS if kinds is None else kinds
    for m in (compat or {}).get("missing", []):
        if m.get("required") and m.get("kind") in kinds:
            return f'Requires {m["text"]} (auto-rejected)'
    return None
