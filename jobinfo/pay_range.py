"""The lowest and highest pay a job states, and how they compare with the pay you want (SALARY_IF_NOT_POSTED, a year).

The program reads pay from the job site's pay field, or from the posting's text when that is empty. Nothing here guesses: pay it can't
read, or that can't be a wage (a $500 bonus), counts as not stated.
"""

import math
import re

from jobinfo.salary import salary_from_text

PER_YEAR = {"hour": 2080, "day": 260, "week": 52, "month": 12, "year": 1}
LEAST_A_YEAR = 15000     # less than this for full-time work isn't a wage: a bonus or a stipend
_UNITS = [("hour", r"hour|\bhr\b"), ("day", r"\bday\b|daily"), ("week", r"\bweek"), ("month", r"\bmonth"),
          ("year", r"year|\byr\b|annum|annual")]


def units(text: str) -> list[str]:
    return [unit for unit, pattern in _UNITS if re.search(pattern, text, re.IGNORECASE)]


def stated_pay(posted: str) -> tuple[float, float | None, str] | None:
    """("$17 - $22 per hour") -> (17.0, 22.0, "hour"); the second is None when there is only one amount.
    None when there is no amount in dollars, or no telling what it is per."""
    found = re.findall(r"(\d[\d,]*(?:\.\d+)?)\s?([kK])?", posted or "")[:2]
    if not found or re.search(r"CA\$|£|€", posted):
        return None
    amounts = [float(n.replace(",", "")) for n, _k in found]
    if any(k for _n, k in found):   # "$80k - $100k", and "$80 - $100k"
        amounts = [a * 1000 if a < 1000 else a for a in amounts]
    named = units(posted)
    low = amounts[0]
    unit = named[0] if len(named) == 1 else None if named else "hour" if low <= 200 else "year" if low >= 15000 else None
    return (low, amounts[1] if len(amounts) > 1 else None, unit) if unit else None


def _open_ended(amount: float, description: str) -> bool:
    """"From $17 an hour", "$17+": the posting names no highest pay. The pay field keeps only the number."""
    figure = rf"\$\s?{int(amount):,}(?:\.\d+)?"
    thousands = rf"|\$\s?{int(amount) // 1000}\s?[kK]" if amount >= 1000 else ""
    figure = f"(?:{figure}{thousands})"
    return bool(re.search(rf"\b(from|start(s|ing)?( pay)?( at| from)?|at least|minimum( of)?)\W{{0,4}}{figure}|{figure}\s*(\+|(and|&) up|or more)", description or "", re.IGNORECASE))


def pay_range(salary: str | None, description: str | None) -> tuple[float, float, str] | None:
    """(lowest, highest, unit) the job states. The highest is infinite when it says "from $17". None = no pay stated."""
    pay = stated_pay(salary or salary_from_text(description or ""))
    if pay is None:
        return None
    low, high, unit = pay
    if high is None:
        high = math.inf if _open_ended(low, description) else low
    return (low, high, unit) if high >= low and high * PER_YEAR[unit] >= LEAST_A_YEAR else None


def too_low(wanted: float, salary: str | None, description: str | None) -> str | None:
    """Why the job pays too little ("pays at most $18 per hour, you want $21.63"), or None. Without a description (it isn't downloaded
    yet) a single amount isn't judged: it can mean "from"."""
    pay = pay_range(salary, description)
    if pay is None or (description is None and stated_pay(salary)[1] is None):
        return None
    _low, high, unit = pay
    if high * PER_YEAR[unit] >= wanted:
        return None
    return f"pays at most {money(high, unit)} per {unit}, you want {money(wanted / PER_YEAR[unit], unit)}"


def money(amount: float, unit: str) -> str:
    return f"${amount:,.2f}" if unit == "hour" and round(amount, 2) != int(amount) else f"${amount:,.0f}"
