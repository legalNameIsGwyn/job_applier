"""Answers the education questions from the first entry under "education" in resume.json: degree, major and dates.

"End date year" can belong to a school or to a job, so mark_education() first notes which fields sit in an education block:
the ones that follow School, Degree or Major with nothing but dates and GPA in between. Dates are only used there.
"""

import re

from applying.answers.matching import CHOICE_KINDS, normalize, pick_option

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")

# ---- labels
_BLOCK_START = re.compile(
    r"^((name of )?(your |the )?(most recent |last )?(school|university|college|institution)\b"
    r"|(your |the )?(highest )?(degree|level of education|education level)\b"
    r"|(your |the )?(major|discipline|(field|area|course) of study)\b)")
_DATE = re.compile(r"^(?:(start|from)|(end|to))(?: date)?(?: (month|year))?$")
_GRADUATION = re.compile(r"^(?:(?:your|the|expected|anticipated) )*(?:graduation(?: date)?(?: (month|year))?|(?:(date|month|year) of )graduation)$")
_IN_BLOCK = re.compile(r"\bgpa\b|grade point|overall result|minor|did you graduate")

# ---- degrees
_LEVELS = {
    "Associate": r"\bassociate|^a\.?\s?(s|a|as)\b",
    "Bachelor": r"\bbachelor|^b\.?\s?(s|a|sc|eng|tech|fa|ba|b\.?\s?a)\b",
    "Master": r"\bmaster|^m\.?\s?(s|a|sc|eng|ed|fa|ba|b\.?\s?a)\b",
    "Doctor": r"\bdoctor|^ph\.?\s?d\b",
}
_NOT_FINISHED = re.compile(r"\b(no|not|some|without|less|incomplete|pursuing|progress|candidate)\b")


def mark_education(fields: list[dict]) -> list[dict]:
    """Set "section" to "education" on the fields of an education block. Returns the same list."""
    inside = False
    for f in sorted(fields, key=lambda f: int(f["id"])):   # page order: the scan lists radio buttons last
        label = normalize(f["label"])
        if _BLOCK_START.search(label):
            inside = True
        elif not (_DATE.match(label) or _GRADUATION.match(label) or _IN_BLOCK.search(label)):
            inside = False
        if inside:
            f["section"] = "education"
    return fields


def unclear_date(label: str, section: str | None) -> bool:
    """A date box such as "End date year" outside an education block. Its answer depends on the job or course it is
    about, so it is never filled from a rule or an earlier answer, and never remembered."""
    m = _DATE.match(normalize(label))
    return bool(m) and section != "education" and bool(m[2] or m[3])


def parse_degree(text: str) -> tuple[str, str]:
    """("Bachelor of Science", "Computer Science") from "Bachelor of Science in Computer Science - Cum Laude"."""
    plain = re.split(r"\s+[-\u2013\u2014|]\s+|\s*[,(]", text or "")[0].strip()
    name, _, major = plain.partition(" in ")
    return name.strip(), major.strip()


def _month_year(text: str) -> tuple[int | None, str]:
    """(7, "2024") from "07/2024", "July 2024" or "2024-07"; the month is None when there is only a year."""
    year = re.search(r"\b(?:19|20)\d\d\b", text)
    if not year:
        return None, ""
    rest = text[:year.start()] + " " + text[year.end():]
    number = re.search(r"\b(0?[1-9]|1[0-2])\b", rest)
    if number:
        return int(number[1]), year[0]
    word = re.search(r"[a-z]{3,}", rest.lower())
    names = [i for i, m in enumerate(MONTHS, 1) if word and m.lower().startswith(word[0][:3])]
    return (names[0] if names else None), year[0]


def parse_years(text: str) -> tuple[tuple, tuple]:
    """(start, end) from "08/2020 - 07/2024", each (month, year). A single date is the end."""
    parts = [p for p in re.split(r"\s+(?:-|to)\s+|\s*[\u2013\u2014]\s*|(?<=\d{4})-(?=(?:19|20)\d\d)", (text or "").strip()) if p]
    start = _month_year(parts[0]) if len(parts) > 1 else (None, "")
    return start, _month_year(parts[-1]) if parts else (None, "")


def _date_answer(date: tuple, part: str | None, kind: str, options: list[str]) -> str | None:
    month, year = date
    if part == "year":
        wanted = [year]
    elif part == "month":
        wanted = [MONTHS[month - 1], MONTHS[month - 1][:3], f"{month:02d}", str(month)] if month else []
        if kind not in CHOICE_KINDS:
            wanted = wanted[2:3]
    else:
        wanted = [f"{month:02d}/{year}", f"{MONTHS[month - 1]} {year}"] if month and year else []
        if kind in CHOICE_KINDS:
            wanted.append(year)
    wanted = [w for w in wanted if w]
    if kind not in CHOICE_KINDS:
        return wanted[0] if wanted else None
    return next((o for w in wanted if (o := pick_option(w, options))), None)


def date_answer(education: dict, field: dict) -> str | None:
    """The answer to a date question about your education, or None when it isn't one or the resume doesn't say."""
    label = normalize(field["label"])
    start, end = parse_years(education.get("years", ""))
    graduation = _GRADUATION.match(label)
    if graduation:
        part = graduation[1] or graduation[2]
        return _date_answer(end, None if part == "date" else part, field["kind"], field.get("options") or [])
    m = _DATE.match(label)
    if not m or field.get("section") != "education":
        return None
    return _date_answer(start if m[1] else end, m[3], field["kind"], field.get("options") or [])


def pick_degree(degree: str, options: list[str]) -> str | None:
    """The option that is this degree: "Bachelor of Science" if offered, else the plain "Bachelor's Degree"."""
    name, major = parse_degree(degree)
    level = next((lv for lv, pattern in _LEVELS.items() if re.search(pattern, name, re.I)), None)
    if not level:
        return pick_option(name, options)
    short = normalize(name).replace(" ", "")
    field = ("science" if re.search(r"\bscience\b", name, re.I) or short[1:] in ("s", "sc")
             else "arts" if re.search(r"\barts\b", name, re.I) or short[1:] == "a" else None)
    same = {normalize(name), short} | ({normalize(f"{level} of {field}"), level[0].lower() + field[0]} if field else set())
    specific, general = [], []
    for o in options:
        n = normalize(o)
        if n in same or n.replace(" ", "") in same:
            return o
        levels = [lv for lv in _LEVELS if re.search(rf"\b{lv.lower()}", n)]
        if levels != [level] or _NOT_FINISHED.search(n):
            continue
        if " in " in n and not (major and normalize(major) in n):
            continue   # a degree in something else
        if " of " not in n:
            general.append(o)
        elif field and re.search(rf"\b{field}\b", n):
            specific.append(o)
    return next(iter(specific + general), None)


def degree_answer(education: dict, kind: str, options: list[str], search=None) -> str | None:
    degree = education.get("degree", "")
    name = parse_degree(degree)[0]
    if not name or kind not in CHOICE_KINDS:
        return name or None
    return pick_degree(degree, options) or (pick_degree(degree, search(name.split()[0])) if search else None)


def major_answer(education: dict, kind: str, options: list[str], search=None) -> str | None:
    major = parse_degree(education.get("degree", ""))[1]
    if not major or kind not in CHOICE_KINDS:
        return major or None
    exact = next((o for o in options if normalize(o) == normalize(major)), None)
    return exact or (pick_option(major, search(major)) if search else None) or pick_option(major, options)
