"""Finding the Submit button on a filled form."""

import re

from applying.park_reasons import Blocked, SUBMIT_NO_BUTTON
from runtime import run_log

# The words of a final Submit button. Anchored on both sides, so "Submit a referral" or "Resubmit" never match.
SUBMIT_WORDS = re.compile(r"^\s*submit(\s+(my|your|the))?(\s+application)?\s*$", re.IGNORECASE)
BUTTONS = "button, input[type=submit], input[type=button], [role=button]"


def _words(element) -> str:
    try:
        text = element.inner_text(timeout=1000) or element.get_attribute("value") or element.get_attribute("aria-label") or ""
    except Exception:
        return ""
    return " ".join(text.split())


def words_now(element) -> str:
    """What a button says: its text, its value, or its name for screen readers."""
    return " ".join(str(element.evaluate("e => e.innerText || e.value || e.getAttribute('aria-label') || e.title || ''")).split())


_picked = None   # the button you picked as Submit for the form that is open: {"page", "url", "element", "text"}


def set_picked(page=None, element=None) -> None:
    """You looked at the page's buttons and said this one submits (remote/send_one.py). Nothing = forget it."""
    global _picked
    _picked = dict(page=page, url=page.url, element=element, text=words_now(element)) if element else None


def _picked_button(page):
    """The button you picked, if it is still the same one. If it isn't, nothing else is taken in its place."""
    picked = _picked
    try:
        same = (picked["url"] == page.url and picked["element"].is_visible() and picked["element"].is_enabled()
                and words_now(picked["element"]) == picked["text"])
    except Exception:   # the page drew itself again
        same = False
    run_log.log("SUBMIT", "the button you picked", words=picked["text"], still_there=same)
    if not same:
        set_picked()
        raise Blocked(SUBMIT_NO_BUTTON, "the button you picked has changed or is gone")
    return picked["element"], picked["text"]


def find_submit_button(page):
    """The button you picked, else the page's single visible, enabled Submit button. Raises Blocked(SUBMIT_NO_BUTTON) for
    none or for several."""
    if _picked and _picked["page"] is page:
        return _picked_button(page)
    found = []
    for frame in page.frames:
        try:
            candidates = frame.locator(BUTTONS).filter(visible=True)
            count = min(candidates.count(), 60)
        except Exception:
            continue
        for i in range(count):
            element = candidates.nth(i)
            text = _words(element)
            if not SUBMIT_WORDS.match(text):
                continue
            try:
                enabled = element.is_enabled()
            except Exception:
                enabled = False
            found.append((element, text, enabled))
    run_log.log("SUBMIT", "button search", matches=len(found), words=" | ".join(t for _e, t, _on in found) or None)
    if not found:
        raise Blocked(SUBMIT_NO_BUTTON, "no button says Submit")
    if len(found) > 1:
        raise Blocked(SUBMIT_NO_BUTTON, f"{len(found)} buttons say Submit; not guessing which one")
    element, text, enabled = found[0]
    if not enabled:
        raise Blocked(SUBMIT_NO_BUTTON, f'the "{text}" button is disabled (the form is probably not complete)')
    return element, text
