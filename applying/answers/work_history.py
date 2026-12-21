"""Answers the work history blocks of a form (employer, title, dates, duties, reason for leaving) from "experience" in resume.json.

mark_work() finds the blocks: an employer and a title with dates, duties or a reason for leaving around them. Each block is about one
job: the first is about your newest job, the next about the one before it. A block that already names an employer keeps that job.
Inside a block nothing else is used, so "Phone" there is never answered with your own number.
"""

import re

from applying.answers.about_job import _company
from applying.answers.education import _date_answer, parse_years
from applying.answers.matching import CHOICE_KINDS, normalize, STATES

_WHICH = r"(?:(?:enter|your|the|name of|current|present|previous|former|past|last|most recent|or) )*"
_PARTS = [(name, re.compile(rf"^{pattern}$")) for name, pattern in (
    ("employer", _WHICH + r"(?:employer|company|organi[sz]ation)(?: s)?(?: name)?"),
    ("title", _WHICH + r"(?:(?:job|position|official) )?(?:title|position|role)(?: (?:title|held))?"),
    ("start", r"(?:(?:employment|job) )?(?:start|from|begin|beginning|hire)(?: date)?(?: (month|year))?|date (?:from|started|hired)"),
    ("end", r"(?:(?:employment|job) )?(?:end|to|until)(?: date)?(?: (month|year))?|date (?:to|ended|left)"),
    ("month", r"month"), ("year", r"year"),
    ("reason", r"(?:your |the )?reasons? (?:for|of) leaving(?: .{0,60})?"),
    ("duties", r"(?:(?:job|your|role|work|main|key|position|summary of|description of) )*(?:duties|responsibilities|description|achievements|accomplishments)"
               r"(?: (?:and|or|performed|key|job|duties|responsibilities|achievements|accomplishments))*"),
    ("now", r"(?:i )?(?:currently|still|presently) (?:work|employed|working)(?: (?:here|there))?|(?:is this )?(?:your )?(?:current|present) (?:job|position|employer)"
            r"|(?:do|are) you (?:currently|still) (?:work|working|employed)(?: (?:here|there))?"),
)]
_PLACE = re.compile(r"^(?:(?:job|work|company|employer) )?(location|city|state)$")
_ABOUT_IT = re.compile(r"supervisor|manager|\bemployer\b|leaving")          # still about that job after its last question
_BETWEEN = re.compile(r"phone|address|zip|postal|country|salary|\bpay\b|wage|hours|contact|email|\btype\b|" + _ABOUT_IT.pattern)


def _part(label: str) -> tuple[str | None, str | None]:
    text = re.sub(r" required$", "", normalize(label))
    for name, pattern in _PARTS:
        m = pattern.match(text)
        if m:
            return name, m[1] if m.re.groups else None
    return None, None


def mark_work(fields: list[dict]) -> list[dict]:
    """Set "section" to "work", "part" and "job" on the fields of each work history block. Returns the same list."""
    blocks, block, waiting = [], None, []

    def close() -> None:
        nonlocal block, waiting
        if block:
            block += [w for w in waiting if _ABOUT_IT.search(normalize(w[0]["label"]))]
            names = {part for _f, part in block}
            if {"employer", "title"} <= names and names - {"employer", "title", None, "now", "location", "city", "state"}:
                blocks.append(block)
        block, waiting = None, []

    for f in sorted(fields, key=lambda f: int(f["id"])):
        part, piece = _part(f["label"])
        label = normalize(f["label"])
        if f.get("section") == "education" or f["kind"] == "file" or (f["kind"] == "checkbox" and part != "now"):
            close()
            continue
        if part in ("employer", "title") and (block is None or part in [p for _f, p in block]):
            close()
            block = []
        if block is None:
            continue
        if part in ("month", "year"):   # "Month" and "Year" twice: when it started, and when it ended
            started = f"start {part}" in [p for _f, p in block]
            part = f"{'end' if started else 'start'} {part}"
        elif part in ("start", "end") and piece:
            part = f"{part} {piece}"
        if part:
            block += waiting + [(f, part)]
            waiting = []
        elif _PLACE.match(label):
            waiting.append((f, _PLACE.match(label)[1]))
        elif _BETWEEN.search(label):
            waiting.append((f, None))
        else:
            close()
    close()
    employers = [next(str(f["value"] or "").strip() for f, part in b if part == "employer") for b in blocks]
    for index, b in enumerate(blocks):
        needed = any(f["required"] for f, _part_ in b)
        for f, part in b:
            f.update(section="work", part=part, job=dict(index=index, employers=employers, required=needed))
    return fields


def jobs_of(resume: dict) -> list[dict]:
    return [e for e in resume.get("experience") or [] if isinstance(e, dict) and e.get("company")]


def share_out(jobs: list[dict], employers: list[str]) -> list[dict | None]:
    """Which job each block is about. employers: what each block has as employer, "" for an empty one."""
    left, out = list(jobs), [None] * len(employers)
    for i, name in enumerate(employers):
        found = next((j for j in left if _company(j["company"]) == _company(name)), None) if name else None
        if found:
            out[i] = found
            left.remove(found)
    for i, name in enumerate(employers):
        if not name and left:
            out[i] = left.pop(0)
    return out


def blocks_missing(resume: dict, fields: list[dict]) -> int:
    """How many blocks the form still needs for all your jobs. 0 when it lists an employer that isn't in resume.json: that is your list."""
    blocks = next((f["job"]["employers"] for f in fields if f.get("section") == "work"), [])
    jobs = jobs_of(resume)
    if any(name and job is None for name, job in zip(blocks, share_out(jobs, blocks))):
        return 0
    return max(0, len(jobs) - len(blocks))


def _shorten(text: str, longest: int | None) -> str:
    if not longest or len(text) <= longest:
        return text
    cut = text[:longest]
    whole = max(cut.rfind("\n"), cut.rfind(". ") + 1)   # end on a whole line or sentence
    return cut[:whole].strip() if whole > longest // 3 else cut.rsplit(" ", 1)[0]


def work_answer(resume: dict, field: dict) -> str | None:
    """The answer to one field of a block. "" = leave it blank (the end date of a job you still have). None = resume.json doesn't say."""
    about, part = field["job"], field.get("part")
    job = share_out(jobs_of(resume), about["employers"])[about["index"]]
    if not job or not part:
        return None
    kind, options = field["kind"], field.get("options") or []
    years = str(job.get("years") or "")
    now = bool(re.search(r"\b(present|current|now)\b", years, re.I))
    if part == "employer":
        return job["company"]
    if part == "title":
        return job.get("role") or None
    if part == "reason":
        return job.get("reason_for_leaving") or None
    if part == "duties":
        bullets = [str(b).strip() for b in job.get("bullets") or [] if str(b).strip()]
        return _shorten("\n".join(bullets) or str(job.get("description") or ""), field.get("max")) or None
    if part == "now":
        return ("Yes" if now else "No") if kind in CHOICE_KINDS else None
    if part in ("location", "city", "state"):
        city, _, state = (s.strip() for s in str(job.get("location") or "").partition(","))
        return {"location": job.get("location"), "city": city, "state": state if state.upper() in STATES else ""}[part] or None
    which, _, piece = part.partition(" ")
    if which == "end" and now:
        return ""
    start, end = parse_years(years)
    return _date_answer(start if which == "start" else end, piece or None, kind, options)
