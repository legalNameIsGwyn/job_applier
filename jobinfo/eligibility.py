"""Citizenship and clearance warnings for display. (What rejects a job is in filtering/hard_blockers.py.)"""

import re

_CITIZEN_RE = re.compile(
    r"(?:u\.?s\.?|united states)\s+citizen(?:ship)?\s+(?:is\s+)?(?:required|only|needed)"
    r"|must be (?:a )?(?:u\.?s\.?|united states) citizen|citizenship (?:is )?required|u\.?s\.? citizens? only", re.I)
_CLEARANCE_RE = re.compile(
    r"security clearance|secret clearance|top[- ]secret|\bts\s*/\s*sci\b|polygraph|active clearance|clearance (?:is )?required", re.I)
_NO_CLEARANCE_RE = re.compile(
    r"no (?:security )?clearance|clearance (?:is )?not required|not require (?:a )?(?:security )?clearance|without (?:a )?clearance", re.I)
_ANSWERED_NO = re.compile(r"[^.\n]{0,40}?:\s*(?:no|false|n/?a)\b", re.I)


def eligibility_flags(title: str, description: str) -> list[str]:
    """Warnings for the top of a rating card: citizenship or clearance requirements (display only)."""
    text = f"{title}\n{description or ''}"
    flags = []
    for m in _CITIZEN_RE.finditer(text):
        if not _ANSWERED_NO.match(text[m.end(): m.end() + 50]):   # "US Citizenship Required: No" is fine
            flags.append("US CITIZENSHIP REQUIRED")
            break
    if _CLEARANCE_RE.search(text) and not _NO_CLEARANCE_RE.search(text):
        required = re.search(r"clearance (?:is )?required|active .{0,20}clearance|must (?:have|hold|obtain|possess)[^.]{0,40}clearance", text, re.I)
        flags.append("SECURITY CLEARANCE REQUIRED" if required else "SECURITY CLEARANCE MENTIONED")
    return flags
