"""Picks your school from a dropdown: your school if it is listed, otherwise "Other".

Long school lists show only the first names until you type, so the list is searched before giving up on it.
"""

import re

from applying.answers.matching import normalize

_OTHER = re.compile(r"^other\b|not (listed|found|on (the|this) list)", re.I)


def _plain(name: str) -> str:
    """Lower case, no punctuation, "St." and "Saint" alike, no leading "The"."""
    return re.sub(r"^the ", "", re.sub(r"\bst\b", "saint", normalize(name)))


def spellings(school: str) -> list[str]:
    """What to type to find the school: its name, then the other way to write Saint / St."""
    out = [school]
    if re.search(r"\bSaint\b", school, re.I):
        out += [re.sub(r"\bSaint\b", "St.", school, flags=re.I), re.sub(r"\bSaint\b", "St", school, flags=re.I)]
    elif re.search(r"\bSt\b\.?", school, re.I):
        out.append(re.sub(r"\bSt\b\.?", "Saint", school, flags=re.I))
    return out


def pick_school(school: str, options: list[str]) -> str | None:
    """The option that is this school. A longer name (a campus) counts only when it is the only one that fits."""
    wanted = _plain(school)
    same = [o for o in options if _plain(o) == wanted]
    if same:
        return same[0]
    longer = {o for o in options if _plain(o).startswith(wanted + " ")}
    return longer.pop() if len(longer) == 1 else None


def pick_other(options: list[str]) -> str | None:
    exact = next((o for o in options if normalize(o) == "other"), None)
    return exact or next((o for o in options if _OTHER.search(o.strip())), None)


def choose_school(school: str, options: list[str], search=None) -> tuple[str, str] | None:
    """(option, source) or None when neither the school nor "Other" is offered. search(text) -> the options it brings up."""
    found = pick_school(school, options)
    if not found and search:
        for text in spellings(school):
            found = pick_school(school, search(text))
            if found:
                break
    if found:
        return found, "rule"
    other = pick_other(options) or (pick_other(search("Other")) if search else None)
    return (other, "other") if other else None
