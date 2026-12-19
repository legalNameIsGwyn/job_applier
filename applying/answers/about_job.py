"""Answers that depend on the job as well as on you: pay, having worked there before, onsite work, travel, U.S. person.

Each function returns the answer, or None when it can't be sure: the question is then looked up in your saved answers,
and otherwise the job is parked or you are asked. Nothing here guesses.
"""

import re

import config.apply_settings as _cfg
from applying.answers.matching import normalize
from jobinfo.salary import salary_from_text

PER_YEAR = {"hour": 2080, "day": 260, "week": 52, "month": 12, "year": 1}
_UNITS = [("hour", r"hour|\bhr\b"), ("day", r"\bday\b|daily"), ("week", r"\bweek"), ("month", r"\bmonth"),
          ("year", r"year|\byr\b|annum|annual")]
_COMPANY_ENDINGS = r"( (inc|incorporated|llc|llp|lp|ltd|limited|corp|corporation|co|company))+$"


def _units(text: str) -> list[str]:
    return [unit for unit, pattern in _UNITS if re.search(pattern, text, re.IGNORECASE)]


def lowest_pay(posted: str) -> tuple[float, str] | None:
    """("$17 - $22 per hour") -> (17.0, "hour"). None when there is no amount in dollars, or no telling what it is per."""
    found = re.findall(r"(\d[\d,]*(?:\.\d+)?)\s?([kK])?", posted or "")
    if not found or re.search(r"CA\$|£|€", posted):
        return None
    amount = float(found[0][0].replace(",", ""))
    if amount < 1000 and any(k for _n, k in found):   # "$80k - $100k", and "$80 - $100k"
        amount *= 1000
    units = _units(posted)
    unit = units[0] if len(units) == 1 else None if units else "hour" if amount <= 200 else "year" if amount >= 15000 else None
    return (amount, unit) if unit else None


def salary_answer(label: str, job: dict, number_only: bool = False) -> str | None:
    """The lowest pay the posting gives, or SALARY_IF_NOT_POSTED a year. Given per hour or per year when the question says which."""
    posted = job.get("salary") or salary_from_text(job.get("description") or "")
    if posted:
        pay = lowest_pay(posted)
    else:
        fallback = getattr(_cfg, "SALARY_IF_NOT_POSTED", None)
        pay = (float(fallback), "year") if fallback else None
    if not pay:
        return None
    amount, unit = pay
    asked = _units(label)
    if len(asked) == 1 and asked[0] != unit:
        amount, unit = amount * PER_YEAR[unit] / PER_YEAR[asked[0]], asked[0]
    digits = f"{amount:,.2f}" if unit == "hour" and round(amount, 2) != int(amount) else f"{amount:,.0f}"
    return digits.replace(",", "") if number_only else f"${digits} per {unit}"


def _company(name: str) -> str:
    return re.sub(_COMPANY_ENDINGS, "", normalize(name))


def _mentions(name: str, text: str) -> bool:
    return len(name) >= 3 and bool(re.search(rf"\b{re.escape(name)}\b", text))


def worked_here(label: str, job: dict, resume: dict) -> str | None:
    """"Have you worked for us before?": Yes when the company is in your resume's experience, No when it isn't.
    None when the question isn't plainly about this company (a family member, an application, another employer)."""
    text = normalize(label)
    if re.match(r"if\b", text) or re.search(r"\b(applied|apply|application|interview\w*|family|relatives?|friends?|spouse|anyone|never|not"
                                            r"|how|why|when|list|discharged|terminated|dismissed|resign\w*)\b", text):
        return None
    mine = [_company(e.get("company", "")) for e in resume.get("experience") or [] if isinstance(e, dict)]
    if any(_mentions(name, text) for name in mine):
        return "Yes"
    here = _company(job.get("company", ""))
    if not (_mentions(here, text) or re.search(r"\b(this|our|the) (company|organi[sz]ation|firm|employer)\b|\b(for|by|with|at) us\b", text)):
        return None
    return "Yes" if any(m and (m == here or here.startswith(m + " ") or m.startswith(here + " ")) for m in mine if here) else "No"


def onsite_ok(label: str, job: dict) -> str | None:
    """Yes to working onsite up to ONSITE_DAYS_MAX days a week. None when the question names a place: that is about the commute."""
    days = [int(n) for pair in re.findall(r"(\d+)(?:\s*(?:-|–|to)\s*(\d+))?\+?\s*(?:x\b|days?|times)", label, re.IGNORECASE) for n in pair if n]
    if any(d > getattr(_cfg, "ONSITE_DAYS_MAX", 0) for d in days) or not getattr(_cfg, "ONSITE_DAYS_MAX", 0):
        return None
    known = set(normalize(job.get("company", "")).split()) | {"i", "monday", "tuesday", "wednesday", "thursday", "friday"}
    names = re.findall(r"(?<![.?!:])\s+\(?([A-Z][\w'&-]*)", label.strip())
    if re.search(r"\b\d{5}\b", label) or any(normalize(n) not in known for n in names):
        return None
    return "Yes"


def why_left(label: str, field: dict, resume: dict) -> str | None:
    """"Reason for leaving": the reason_for_leaving of that job in resume.json. Which job is read from the question or from
    what is filled in next to it. None (you are asked) for a job you still have, or when it isn't clear which one is meant."""
    jobs = [e for e in resume.get("experience") or [] if isinstance(e, dict) and _company(e.get("company", ""))]
    for text in (label, field.get("beside") or ""):
        words = normalize(text)
        named = [e for e in jobs if _mentions(_company(e["company"]), words)]
        if len(named) == 1:
            return named[0].get("reason_for_leaving") or None
    last = re.search(r"\b(last|previous|most recent|former|prior)\b", label, re.IGNORECASE)
    if not last or field.get("nth") or re.search(r"\b(current|present)\b", label, re.IGNORECASE):
        return None
    ended = [e for e in jobs if not re.search(r"\b(present|current|now)\b", str(e.get("years", "")), re.IGNORECASE)]   # newest first
    return (ended[0].get("reason_for_leaving") or None) if ended else None


def travel_ok(label: str) -> str | None:
    """Yes to travelling up to TRAVEL_MAX_PERCENT of the time."""
    most = getattr(_cfg, "TRAVEL_MAX_PERCENT", None)
    return "Yes" if most and all(int(n) <= most for n in re.findall(r"(\d+)\s?%", label)) else None


def travel_percent(options: list[str]) -> str | None:
    """TRAVEL_MAX_PERCENT, or the choice that goes up to it: of "0-25%", "26-50%" and "51-100%" the second one for 50."""
    most = getattr(_cfg, "TRAVEL_MAX_PERCENT", None)
    if not most or not options:
        return f"{most}%" if most else None
    ranges = [(option, [int(n) for n in re.findall(r"\d+", option)]) for option in options]
    return next((o for o, n in ranges if n and max(n) == most), None) or next((o for o, n in ranges if len(n) == 2 and n[0] <= most <= n[1]), None)


def us_person(resume: dict) -> str | None:
    """Citizens and permanent residents (green card) are U.S. persons. Anything else in work_authorization is left for you."""
    status = str(resume.get("work_authorization") or "")
    if re.search(r"\bnot?\b|pending|applied|expired", status, re.IGNORECASE):
        return None
    return "Yes" if re.search(r"green card|permanent resident|u\.?\s?s\.? citizen|american citizen", status, re.IGNORECASE) else None
