"""A posting in a few lines: its key bullets and its first real sentences. No model needed."""

import re

_SECTIONS = {
    "Responsibilities": r"responsibilit|what you.?ll do|you will|duties|the role|day[- ]to[- ]day|in this role",
    "Requirements": r"requirement|qualification|you have|what you.?ll need|must have|skills|looking for|who you are|minimum|experience",
    "Nice to have": r"nice to have|preferred|bonus|plus|desired",
}
_BULLET_RE = re.compile(r"^\s*(?:[-*•·▪●◦–]|\d+[.)])\s+(.*\S)")


def summary_points(description: str, per_section: int = 3, width: int = 140) -> dict[str, list[str]]:
    """The key bullets of a posting, grouped as Responsibilities / Requirements / Nice to have.

    Uses the posting's own bullet lists under their headings. If the text has no bullets
    (many descriptions are flattened), it falls back to the sentences that mention
    requirements or duties.
    """
    out: dict[str, list[str]] = {name: [] for name in _SECTIONS}
    section = None
    for line in (description or "").splitlines():
        stripped = line.strip(" \t*#_:")
        bullet = _BULLET_RE.match(line)
        if bullet:
            if section and len(out[section]) < per_section:
                out[section].append(_clip(bullet.group(1), width))
        elif stripped and len(stripped) < 70:  # a short line that is probably a heading
            section = next((name for name, pat in _SECTIONS.items() if re.search(pat, stripped, re.I)), section)
    if any(out.values()):
        return {k: v for k, v in out.items() if v}

    sentences = re.split(r"(?<=[.!?])\s+", " ".join((description or "").split()))
    for s in sentences:
        if not _usable(s):
            continue
        for name, pattern in (("Requirements", r"requir|must|experience (with|in)|proficien|knowledge of|degree"),
                              ("Responsibilities", r"responsible|you will|design|develop|build|maintain|collaborate")):
            if len(out[name]) < per_section and 25 <= len(s) and re.search(pattern, s, re.I):
                out[name].append(_clip(s, width))
                break
    return {k: v for k, v in out.items() if v}


def _clip(text: str, width: int) -> str:
    text = " ".join(text.split())
    if len(text) <= width:
        return text
    return text[: width - 1].rsplit(" ", 1)[0].rstrip(" ,;:-–(") + "…"      # cut at a word, never mid-word


_BOILERPLATE = re.compile(
    r"equal (?:employment )?opportunity|\beeo\b|affirmative action|compensation|salary range|pay range|base pay|"
    r"\bbenefits?\b|401\(?k\)?|req(?:uisition)?\.? ?(?:id|#|no)|job (?:id|number|code|posting)|about (?:us|the company)|"
    r"who we are|our (?:mission|values|culture)|click |apply (?:now|today)|privacy|e-verify|accommodation|"
    r"disabilit|veteran|background check|drug[- ]free|citizenship required|clearance|"
    r"is an? (?:leading|global|world)|leader in|founded in|headquartered",
    re.I,
)


def _usable(sentence: str) -> bool:
    """False for header junk (SHOUTING text, 'Req ID: ... Location: ...') and company / legal boilerplate."""
    letters = [c for c in sentence if c.isalpha()]
    if not letters or sum(c.isupper() for c in letters) / len(letters) > 0.6:
        return False
    return sentence.count(":") < 2 and not _BOILERPLATE.search(sentence)


def posting_summary(description: str, max_sentences: int = 3) -> str:
    """The first few real sentences of a posting: prose only (no bullets or headings), no boilerplate."""
    lines = [ln.strip() for ln in (description or "").splitlines() if ln.strip()]
    prose = [ln for ln in lines if not _BULLET_RE.match(ln) and (len(ln) >= 70 or ln.endswith((".", "!", "?")))]
    text = " ".join((" ".join(prose) if len(lines) > 1 else description or "").split())
    picked = []
    for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", text):
        s = s.strip(" -•*·")
        if 40 <= len(s) <= 400 and _usable(s):
            picked.append(s)
            if len(picked) == max_sentences:
                break
    return " ".join(picked)
