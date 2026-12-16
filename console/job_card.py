"""One job's full picture in the terminal: numbers, requirements, gaps, notes and the link."""

import re

from console.colors import paint, role
from console.layout import INDENT, LABEL, link, WIDTH, wrap
from console.lines import decision


def score_color(score) -> str:
    try:
        score = float(score)
    except (TypeError, ValueError):
        return "gray"
    return "green" if score >= 7 else "yellow" if score >= 5 else "gray"


def fmt_score(score) -> str:
    """7 -> '7.0', 6.15 -> '6.2'; lines up in a column."""
    try:
        return f"{float(score):.1f}"
    except (TypeError, ValueError):
        return "n/a"


def _field(label: str, value: str, color: str, bold: bool = False) -> str:
    """   label    value...   The label is bold in the section's color, the text wraps under itself."""
    first = INDENT + paint(label.ljust(LABEL), color, True) + " "
    return wrap(value, first, INDENT + " " * (LABEL + 1), color=color, bold=bold)


def _bullets(label: str, items: list[str], color: str) -> str:
    """First item next to the label, the rest as '→ item' lines below it."""
    pad = INDENT + " " * (LABEL + 1)
    out = [_field(label, items[0], color)]
    out += [wrap(item, pad + paint("→ ", color), pad + "  ", color=color) for item in items[1:]]
    return "\n".join(out)


def _flow(parts: list[list[tuple[str, str, bool]]]) -> None:
    """Print parts (each a list of (text, color, bold)) on one line separated by ' · ', starting a new line when full."""
    sep, lines, cur, used = paint("  ·  ", "gray"), [], [], 0
    for part in parts:
        plain = "".join(text for text, _, _ in part)
        need = len(plain) + (5 if cur else 0)
        if cur and len(INDENT) + used + need > WIDTH:
            lines.append(cur)
            cur, used, need = [], 0, len(plain)
        cur.append("".join(paint(text, color, bold) for text, color, bold in part))
        used += need
    if cur:
        lines.append(cur)
    for line in lines:
        print(INDENT + sep.join(line))


def _site(job: dict) -> str:
    url = job.get("apply_url") if (job.get("apply_url") or "").startswith("http") else job.get("job_url", "")
    host = re.sub(r"^https?://(www\.)?", "", url or "").split("/")[0]
    parts = host.split(".")
    return parts[-2] if len(parts) >= 2 else host


_STOP = {"a", "an", "and", "or", "of", "the", "to", "in", "with", "for", "on", "at", "as", "by", "is", "are", "be", "you", "your"}


def _key_words(text: str) -> set[str]:
    """The meaningful words of a line, cut to 6 letters so 'system' and 'systems' count as one."""
    text = re.sub(r"\(\s*\d+\s*\)", " ", text.lower())          # "Two (2) years" -> "two years"
    return {w[:6] for w in re.findall(r"[a-z0-9+#]+", text) if w not in _STOP and len(w) > 1}


def _same(a: str, b: str) -> bool:
    """True when two lines say (nearly) the same thing: 80% of the shorter one's words are in the other."""
    ka, kb = _key_words(a), _key_words(b)
    return min(len(ka), len(kb)) >= 3 and len(ka & kb) / min(len(ka), len(kb)) >= 0.8


def _cut(text: str, n: int) -> str:
    """At most n characters, cut at a word boundary and ended with …   A trailing '...' becomes … too."""
    text = " ".join(str(text).split())
    clipped = text.endswith(("...", "…"))
    if clipped:
        text = text.rstrip(".…").rstrip(" ,;:-–(")
    if len(text) > n:
        text = text[: n - 1].rsplit(" ", 1)[0].rstrip(" ,;:-–(")
        clipped = True
    return text + ("…" if clipped else "")


def _gaps(job: dict) -> tuple[list[str], list[str], list[str]]:
    """(hard blockers, missing licenses/certifications, other gaps): the detailed check's missing requirements
    plus the scorer's gaps, no repeats."""
    hard, lic, other = [], [], []

    def seen_already(text: str) -> bool:
        low = text.lower()
        return any(_same(text, s) or low in s.lower() or s.lower() in low for s in hard + lic + other)

    missing = [m for m in (job.get("compat_missing") or []) if isinstance(m, dict) and m.get("text")]
    for m in sorted(missing, key=lambda m: not m.get("hard")):
        text = m["text"].strip()
        if not seen_already(text):
            group = hard if m.get("hard") else lic if m.get("kind") == "license_or_certification" else other
            group.append(text)
    for g in job.get("gaps") or []:
        text = str(g).strip()
        if text and not seen_already(text):
            other.append(text)
    return hard, lic, other[:4]


def _short_note(note: str) -> str:
    """'Asks for 2+ year(s) of experience' -> '2+ yrs experience', and similar, to keep the notes line short."""
    note = note.replace("Work setup mentioned: ", "")
    note = re.sub(r"^Asks for (\d+)\+ year\(s\) of experience$", r"\1+ yrs experience", note)
    note = re.sub(r"^Mentions a degree: ", "degree: ", note)
    return note


def job_block(job: dict, mode: str | None = None, meta: list[tuple[str, str]] | None = None,
              plain_link: bool = False) -> None:
    """A job's full picture: a header (title, company, place, numbers), then what is not in the header.

    Uses only what is already stored (no model calls). Lines with nothing to show are left out.
    Each part has its own color; change them in CONSOLE_COLORS (config/theme.py).
    meta: optional (label, value) pairs for one gray line under the numbers, e.g. [("db id", "11")].
    plain_link: show the full URL as text instead of the clickable "open posting".
    """
    from jobinfo.eligibility import eligibility_flags
    from jobinfo.notes import special_notes
    from jobinfo.salary import salary_from_text
    from jobinfo.summary import posting_summary, summary_points

    desc = job.get("description") or ""
    url = job["apply_url"] if (job.get("apply_url") or "").startswith("http") else job.get("job_url", "")
    label = role("label")

    # ---- header
    print(wrap(job.get("title", ""), color=role("job_title"), bold=True))
    _flow([[(text, role(name), False)] for name, text in (("company", job.get("company")), ("location", job.get("location"))) if text])

    score, detail, rough = job.get("match_score"), job.get("compat_detail_pct"), job.get("compat_pct")
    numbers = [[("suitability ", label, False),
                (f"{fmt_score(score)}/10", role("suitability", score_color(score)), True)]]
    pct = detail if detail is not None else rough
    if pct is None:
        numbers.append([("compat ", label, False), ("n/a", "gray", False)])
    else:
        text = f"{pct:g}%" + (" (capped)" if detail is not None and job.get("compat_capped") else "") \
            + ("" if detail is not None else " (rough)")
        numbers.append([("compat ", label, False), (text, role("compat", score_color(pct / 10)), False)])
    if _site(job):
        numbers.append([("site ", label, False), (_site(job), role("site"), False)])
    if mode:
        numbers.append([("docs ", label, False), (mode, role("docs"), False)])
    salary = job.get("salary") or salary_from_text(desc)
    if salary:
        numbers.append([("pay ", label, False), (salary, role("salary"), True)])
    _flow(numbers)

    if meta:
        _flow([[(f"{name} ", "gray", False), (str(value), "gray", False)] for name, value in meta if value])
    hard, lic, gaps = _gaps(job)
    if hard:
        mark = paint("✗ blocker  ", role("blocker"), True)
        print(wrap(", ".join(hard), INDENT + mark, INDENT + " " * 11, color=role("blocker")))
    if lic:
        mark = paint("⚠ license  ", role("license"), True)
        print(wrap(", ".join(lic), INDENT + mark, INDENT + " " * 11, color=role("license")))

    # ---- body: only what the header does not already say
    print()
    about = posting_summary(desc, 2)
    if about:
        print(_field("about", _cut(about, 260), role("about")))

    reqs = [_cut(r, 120) for r in summary_points(desc, per_section=3, width=140).get("Requirements", [])]
    reqs = [r for r in reqs if not any(_same(r, g) for g in hard + lic +gaps)]    # a missing one is listed under gaps
    if reqs:
        print(_bullets("requires", reqs, role("requires")))

    has = [str(s) for s in (job.get("matched_skills") or [])][:6]
    if has:
        print(_field("has", ", ".join(has), role("has")))

    if gaps:
        print(_bullets("gaps", gaps, role("gaps")))

    place = (job.get("location") or "").lower()
    notes = [_short_note(n) for n in special_notes(job.get("title", ""), job.get("location", ""), desc)]
    notes = [n for n in notes if n.lower() not in place]
    if notes:
        print(_field("notes", " · ".join(notes), role("notes")))

    if url:
        shown = paint(url, role("link")) if plain_link else link(url)
        print(INDENT + paint("link".ljust(LABEL), role("link"), True) + " " + shown)

    if not hard:
        for flag in eligibility_flags(job.get("title", ""), desc):
            decision("warn", f"eligibility: {flag}")
