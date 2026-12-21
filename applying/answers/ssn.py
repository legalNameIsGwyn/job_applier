"""Your social security number, when you saved it as an answer: written the way the form wants it, and kept out of logs and messages."""

import re

_SSN = re.compile(r"social security (number|no\b|#)|\bssn\b", re.I)
_PART = re.compile(r"\blast\s+(4|four)\b", re.I)
_PLAIN = re.compile(r"\b(no|without|omit|exclude) (any )?(dash|hyphen)|\b(digits|numbers) only\b|\bonly (digits|numbers)\b", re.I)


def is_ssn(label: str) -> bool:
    return bool(_SSN.search(label))


def as_asked(value: str, label: str, longest: int | None = None) -> str:
    """123-45-6789, or only the digits when the form says so or has no room for the dashes. Anything but nine digits stays as it is."""
    digits = re.sub(r"[\s-]", "", value)
    if not is_ssn(label) or _PART.search(label) or not re.fullmatch(r"\d{9}", digits):
        return value
    if _PLAIN.search(label) or (longest and longest < 11):
        return digits
    return f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"


def hidden(value: str) -> str:
    """What logs, reports and Discord show instead."""
    return f"(hidden, {len(re.sub(r'[^0-9]', '', value))} digits)"
