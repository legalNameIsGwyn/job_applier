"""Phone boxes that start out holding only a country code.

Many forms put "+1" (or an empty mask such as "(___) ___-____") in the phone box before you type anything. That is not
an answer, so the box must still be filled. The country code is typed with the number, because these boxes often read
the first digits as the country.
"""

import re

_PHONE = re.compile(r"phone|mobile|\bcell\b|\btel\b|telephone", re.I)
_NOT_THE_NUMBER = re.compile(r"country|code|\bext\b|extension|type", re.I)
_WITH_CODE = re.compile(r"\b(with|incl(uding|ude|\.)?)\s+(the |your |a )?country code", re.I)   # "Phone number with country code"


def _is_number_box(f: dict) -> bool:
    label = _WITH_CODE.sub("", f["label"])
    return f["kind"] == "text" and bool(_PHONE.search(label)) and not _NOT_THE_NUMBER.search(label)


def asks_for_code(f: dict) -> bool:
    """True when the question itself wants the country code in front of the number."""
    return _is_number_box(f) and bool(_WITH_CODE.search(f["label"]))


def only_country_code(f: dict) -> bool:
    """True when a scanned field is a phone box with something in it, but no number yet."""
    if not _is_number_box(f):
        return False
    value = f["value"].strip()
    return bool(value) and not re.search(r"[a-z]", value, re.I) and len(re.sub(r"\D", "", value)) <= 3


def with_country_code(existing: str, number: str) -> str:
    """The number to type into a box that held `existing`: a 10-digit U.S. number gets +1 in front if a code was there."""
    has_code = bool(re.search(r"\d", existing))
    return f"+1 {number}" if has_code and len(re.sub(r"\D", "", number)) == 10 else number


def type_number(box, number: str) -> None:
    """Fill the box and check the number stayed. Types it key by key if filling at once did not take. Raises if neither does."""
    wanted = re.sub(r"\D", "", number)[-10:]

    def stayed() -> bool:
        return re.sub(r"\D", "", box.input_value(timeout=2000)).endswith(wanted)

    box.fill(number, timeout=10000)
    if not stayed():
        box.fill("", timeout=2000)
        box.press_sequentially(number, delay=40)
        if not stayed():
            raise ValueError("the phone box did not keep the number")
