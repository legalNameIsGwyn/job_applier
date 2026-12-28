"""Answers that depend on the job as well as on you: pay, having worked there before, onsite work, travel, U.S. person.

Each function returns the answer, or None when it can't be sure: the question is then looked up in your saved answers,
and otherwise the job is parked or you are asked. Nothing here guesses.
"""

import math
import re

import config.apply_settings as _cfg
from applying.answers.matching import normalize
from jobinfo.pay_range import money, pay_range, PER_YEAR, stated_pay, units
from jobinfo.salary import salary_from_text

_COMPANY_ENDINGS = r"( (inc|incorporated|llc|llp|lp|ltd|limited|corp|corporation|co|company))+$"


def salary_answer(label: str, job: dict, number_only: bool = False) -> str | None:
    """The lowest pay the posting gives. When you want more (SALARY_IF_NOT_POSTED) and that is within the range it gives, the pay you
    want. SALARY_IF_NOT_POSTED when no pay is given. Per hour or per year when the question says which."""
    wanted = getattr(_cfg, "SALARY_IF_NOT_POSTED", None)
    posted = job.get("salary") or salary_from_text(job.get("description") or "")
    pay = stated_pay(posted) if posted else (float(wanted), None, "year") if wanted else None
    if not pay:
        return None
    amount, _high, unit = pay
    asked = units(label)
    to = asked[0] if len(asked) == 1 else unit
    amount *= PER_YEAR[unit] / PER_YEAR[to] if to != unit else 1
    stated = pay_range(job.get("salary"), job.get("description")) if posted and wanted else None
    if stated and stated[0] * PER_YEAR[unit] < wanted <= stated[1] * PER_YEAR[unit]:
        amount, highest = wanted / PER_YEAR[to], stated[1] * PER_YEAR[unit] / PER_YEAR[to]
        if to == "hour" and math.ceil(amount) <= highest:
            amount = math.ceil(amount)   # $22, not $21.63
    text = money(amount, to)
    return re.sub(r"[$,]", "", text) if number_only else f"{text} per {to}"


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


_WORK_RIGHTS = re.compile(r"authori[sz](ed|ation)\b.*\b(work|employ)|\b(work|employment)\b.*authori[sz]|\blegally\b.*\b(work|employ)|\beligib\w+\b.*\b(work|employ)"
                          r"|\bright to work\b|\bwork (permit|visa)\b|\bsponsor|\bvisas?\b", re.IGNORECASE)
# Not Georgia and Jersey (also in the U.S.), nor New Mexico.
_ABROAD = re.compile(
    r"\b(canad(a|ian)|british columbia|quebec|(?<!new )mexic(o|an)|united kingdom|u\.?k\b|great britain|britain|england|scotland|wales|(northern )?ireland|european union|e\.?u\b"
    r"|europe|eea|schengen|germany|france|spain|portugal|italy|netherlands|belgium|luxembourg|switzerland|austria|poland|czech(ia| republic)|slovakia|slovenia|hungary|romania"
    r"|bulgaria|greece|cyprus|malta|croatia|serbia|ukraine|russia|turkey|t\u00fcrkiye|denmark|sweden|norway|finland|iceland|estonia|latvia|lithuania|israel|egypt|morocco|nigeria"
    r"|kenya|ghana|south africa|united arab emirates|uae|dubai|saudi arabia|qatar|india|pakistan|bangladesh|sri lanka|nepal|china|hong kong|taiwan|japan|south korea|korea"
    r"|singapore|malaysia|thailand|vietnam|indonesia|philippines|australia|new zealand|brazil|argentina|chile|colombia|peru|ecuador|uruguay|costa rica|panama|guatemala"
    r"|dominican republic|jamaica)\b", re.IGNORECASE)
_US = re.compile(r"\bunited states\b|\bU\.\s?S\b|\bUSA?\b|\b[Aa]merica\b")


def work_abroad(label: str, job: dict) -> str | None:
    """Is this about the right to work, or a visa, outside the U.S.? The rules in config/answers.py only know about the U.S.
    "named": the question names another country. "job": it names none, and the job is in another country."""
    if not _WORK_RIGHTS.search(label):
        return None
    if _ABROAD.search(label):
        return "named"
    country = (job.get("location") or "").split(",")[-1].strip()   # "Toronto, Ontario, Canada", not "Mexico, MO"
    return "job" if not _US.search(label) and _ABROAD.fullmatch(country) else None


def us_person(resume: dict) -> str | None:
    """Citizens and permanent residents (green card) are U.S. persons. Anything else in work_authorization is left for you."""
    status = str(resume.get("work_authorization") or "")
    if re.search(r"\bnot?\b|pending|applied|expired", status, re.IGNORECASE):
        return None
    return "Yes" if re.search(r"green card|permanent resident|u\.?\s?s\.? citizen|american citizen", status, re.IGNORECASE) else None
