"""The pay of a job: from the fields the job site returns, or from the posting's text."""

import re


def _number(value) -> float | None:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if n == n and n > 0 else None  # n == n is False for NaN


def format_salary(min_amount, max_amount, interval=None, currency=None) -> str:
    """The salary fields JobSpy returns, as readable text ('' if the posting gave none)."""
    lo, hi = _number(min_amount), _number(max_amount)
    if lo is None and hi is None:
        return ""
    symbol = {"USD": "$", "CAD": "CA$", "GBP": "£", "EUR": "€"}.get(str(currency or "USD").upper(), "")
    money = lambda v: f"{symbol}{v:,.0f}"
    span = money(lo) if hi is None or lo == hi else money(hi) if lo is None else f"{money(lo)} - {money(hi)}"
    unit = {"yearly": "per year", "monthly": "per month", "weekly": "per week", "daily": "per day",
            "hourly": "per hour"}.get(str(interval or "").lower(), "")
    return f"{span} {unit}".strip()


_AMOUNT = r"\$\s?\d{1,3}(?:,\d{3})*(?:\.\d+)?\s?[kK]?"
_PER = r"\s*(?:/|per|an?)\s*(?:hour|hr|year|yr|annum|month)"
_RANGE_RE = re.compile(rf"{_AMOUNT}\s*(?:-|–|—|to)\s*(?:{_AMOUNT}|\d{{1,3}}(?:,\d{{3}})*(?:\.\d+)?\s?[kK]?)(?:{_PER})?", re.I)
_SINGLE_RE = re.compile(rf"{_AMOUNT}{_PER}", re.I)


def salary_from_text(description: str) -> str:
    """A pay range or rate quoted in the posting text ('' if none is found)."""
    text = " ".join((description or "").split())
    for regex in (_RANGE_RE, _SINGLE_RE):
        for m in regex.finditer(text):
            found = m.group(0).strip(" .,;")
            nums = [float(n.replace(",", "")) * (1000 if k else 1)
                    for n, k in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s?([kK])?", found)]
            if nums and min(nums) >= 10:   # ignores tiny numbers that aren't pay
                window = text[max(0, m.start() - 60): m.end() + 40].lower()
                if re.search(r"salary|pay|compensation|wage|rate|hour|year|annual|base|range|\bper\b|/", window):
                    return found
    return ""
