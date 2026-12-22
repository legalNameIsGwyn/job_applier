"""Reads the job posting behind the open form: the title, company, place, pay and description.

Most sites describe their job for search engines in a block of data (schema.org JobPosting). Only that is trusted by itself.
From a page without it, what could be the title and the company is only a suggestion, and you are asked.
"""

import json
import re

from jobinfo.pay_range import stated_pay

LEAST_WORDS = 40   # a shorter description isn't one
_UNITS = {"hour": "an hour", "day": "a day", "week": "a week", "month": "a month", "year": "a year"}


def plain_text(html: str) -> str:
    """The words of a piece of HTML, a line for each paragraph and "- " before each bullet."""
    from bs4 import BeautifulSoup
    text = str(html or "")
    if "&lt;" in text:   # some sites write the tags as text
        text = BeautifulSoup(text, "html.parser").get_text()
    soup = BeautifulSoup(text, "html.parser")
    for li in soup.find_all("li"):
        li.insert(0, "- ")
    for mark in soup.find_all(["b", "strong", "em", "i", "span", "a", "u"]):
        mark.unwrap()
    soup.smooth()
    lines = (" ".join(line.split()) for line in soup.get_text("\n").splitlines())
    return re.sub(r"(^|\n)-\n", r"\1- ", "\n".join(line for line in lines if line))


def _first(value) -> dict:
    value = value[0] if isinstance(value, list) and value else value
    return value if isinstance(value, dict) else {}


def _find(data) -> dict | None:
    """The JobPosting somewhere in a block of data."""
    if isinstance(data, list):
        return next((found for item in data if (found := _find(item))), None)
    if not isinstance(data, dict):
        return None
    kind = data.get("@type")
    if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
        return data
    return _find(data.get("@graph")) or _find(data.get("mainEntity"))


def _place(data: dict) -> str:
    address = _first(data.get("jobLocation")).get("address")
    if isinstance(address, str):
        return address.strip()
    parts = [_first(address).get(k) for k in ("addressLocality", "addressRegion")]
    return ", ".join(p.strip() for p in parts if isinstance(p, str) and p.strip())


def _pay(data: dict) -> str | None:
    pay = _first(data.get("baseSalary"))
    value = pay.get("value")
    amounts = [value.get("minValue") or value.get("value"), value.get("maxValue")] if isinstance(value, dict) else [value]
    unit = _UNITS.get(str((value.get("unitText") if isinstance(value, dict) else None) or pay.get("unitText") or "").lower())
    try:
        numbers = [float(a) for a in amounts if a]
    except (TypeError, ValueError):
        return None
    if not numbers or not unit or str(pay.get("currency") or "USD").upper() != "USD":
        return None
    text = " - ".join(f"${n:,.2f}".removesuffix(".00") for n in dict.fromkeys(numbers)) + f" {unit}"
    return text if stated_pay(text) else None


def _blocks(raw) -> list[str]:
    """What the extension sent as blocks of data, or a page's HTML."""
    from bs4 import BeautifulSoup
    if isinstance(raw, str):
        return [s.get_text() for s in BeautifulSoup(raw, "html.parser").find_all("script", type="application/ld+json")]
    return [b for b in raw or [] if isinstance(b, str)]


def _line(value) -> str:
    return " ".join(str(value or "").split())[:200]


def read_posting(sent) -> tuple[dict, bool]:
    """({title, company, location, salary, description}, whether it can be used without asking you).

    sent: {"typed": the same, from you} or {"blocks": [...], "html": the posting's page, "title", "company", "text"}."""
    sent = sent if isinstance(sent, dict) else {}
    typed = sent.get("typed")
    if isinstance(typed, dict):
        found = {k: _line(typed.get(k)) for k in ("title", "company", "location")}
        found.update(salary=None, description=str(typed.get("description") or "").strip()[:30000])
        return found, usable(found)
    for block in _blocks(sent.get("blocks")) + _blocks(sent.get("html") or ""):
        try:
            data = _find(json.loads(block, strict=False))
        except ValueError:
            continue
        if data:
            employer = data.get("hiringOrganization")
            found = dict(title=_line(plain_text(data.get("title"))), company=_line(employer if isinstance(employer, str) else _first(employer).get("name")),
                         location=_line(_place(data)), salary=_pay(data), description=plain_text(data.get("description"))[:30000])
            if usable(found):
                return found, True
    guess = dict(title=_line(sent.get("title")), company=_line(sent.get("company")), location="", salary=None,
                 description=str(sent.get("text") or "").strip()[:30000])
    return guess, False


def usable(posting: dict) -> bool:
    return bool(posting["title"] and posting["company"] and len(posting["description"].split()) >= LEAST_WORDS)
