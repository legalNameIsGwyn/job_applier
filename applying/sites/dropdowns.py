"""Putting a value into one scanned field: text, select, radio and the dropdown widgets many sites build themselves."""

import json
import re

from applying.answers.matching import normalize, pick_option
from runtime import run_log

SEARCH_MAX_MS = 4000      # how long a dropdown gets to find what was typed
FIELD_TIMEOUT_MS = 8000   # a box that can't be filled by then won't be
ADDRESS = re.compile(r"^(?!.*e-?mail).*\b(street|address)\b", re.I)   # these boxes only suggest: your own address is fine too
SHOWN_JS = """box => { for (let p = box.parentElement, i = 0; p && i < 5; p = p.parentElement, i++) {
  const hit = p.querySelector('[class*="single-value" i], [class*="singleValue"]'); if (hit) return hit.innerText; } return ''; }"""
OPTIONS = '[role="option"], [role="listbox"] li, [class*="menu-list"] [role="listitem"]'


def set_field(frame, f: dict, value: str) -> None:
    """Put `value` into one scanned field (text, select, radio or dropdown widget). Raises if it does not take."""
    def loc(field_id: str):
        return frame.locator(f'[data-aj="{field_id}"]')

    kind = f["kind"]
    if kind in ("text", "textarea"):
        loc(f["id"]).fill(value, timeout=FIELD_TIMEOUT_MS)
    elif kind == "select":
        loc(f["id"]).select_option(label=value, timeout=FIELD_TIMEOUT_MS)
    elif kind == "radio":
        index = f["options"].index(value)
        tick(frame, loc(f["option_ids"][index]))
    elif kind == "checkboxes":   # one question, several boxes: tick the one that fits
        box = loc(f["option_ids"][f["options"].index(value)])
        tick(frame, box)
    elif kind == "buttons":
        button = loc(f["option_ids"][f["options"].index(value)])
        button.click(timeout=FIELD_TIMEOUT_MS)
        frame.wait_for_timeout(150)
        if button.get_attribute("aria-pressed", timeout=2000) != "true":
            raise ValueError("the button did not stay chosen")
    elif kind == "combobox":
        _choose_combobox(frame, loc(f["id"]), value, own_text=bool(ADDRESS.search(f.get("label") or "")))


def tick(frame, target) -> None:
    """Tick a box or a choice the way the page allows: the box itself, its label, or a click made by the page. Raises if it stays off."""
    name = target.get_attribute("id", timeout=2000)
    ways = [lambda: target.check(force=True, timeout=2000), lambda: target.locator("xpath=ancestor::label[1]").click(timeout=1000)]
    if name:
        ways.append(lambda: frame.locator(f"label[for={json.dumps(name)}]").first.click(timeout=1000))
    ways.append(lambda: target.evaluate("e => e.click()"))
    for way in ways:
        try:
            way()
        except Exception as e:
            run_log.log("FORM", "tick tried", error=type(e).__name__)
        if target.is_checked(timeout=2000):
            return
    raise ValueError("it did not stay ticked")


def _open(box) -> None:
    """Click a dropdown open. Some draw their "Select a state" text over the box: then click there anyway, as you would."""
    try:
        box.click(timeout=2000)
    except Exception as e:
        run_log.log("FORM", "dropdown covered, clicking anyway", error=type(e).__name__)
        box.click(timeout=2000, force=True)


def open_combobox_options(frame, box) -> list[str]:
    """Open a dropdown widget and read its choices (empty if it loads them as you type)."""
    try:
        _open(box)
        frame.wait_for_timeout(300)
        options = [t.strip() for t in frame.locator(OPTIONS).filter(visible=True).all_inner_texts() if t.strip()]
        run_log.log("FORM", "dropdown opened", options=len(options))
        return options
    except Exception as e:
        run_log.log("FORM", "dropdown not opened", error=type(e).__name__)
        return []


def _visible_texts(frame) -> list[str]:
    return [t.strip() for t in frame.locator(OPTIONS).filter(visible=True).all_inner_texts()]


def search_combobox(frame, box, text: str) -> list[str]:
    """Type into a dropdown and read what it offers (empty if it can't be typed into or finds nothing)."""
    try:
        before = _visible_texts(frame)
        box.fill(text, timeout=2000)
        last, waited = None, 0
        while waited < SEARCH_MAX_MS:
            frame.wait_for_timeout(250)
            waited += 250
            now = _visible_texts(frame)
            if now and now == last and (now != before or waited >= 1500):   # results are in, and no longer changing
                break
            last = now
        found = [t for t in _visible_texts(frame) if t]
        run_log.log("FORM", "dropdown searched", text=text, options=len(found))
        return found
    except Exception as e:
        run_log.log("FORM", "dropdown can't be searched", error=type(e).__name__)
        return []


def close_dropdown(frame) -> None:
    try:
        (frame.page if hasattr(frame, "page") else frame).keyboard.press("Escape")
        run_log.log("FORM", "dropdown closed")
    except Exception as e:
        run_log.log("FORM", "dropdown not closed", error=type(e).__name__)


def _choose_combobox(frame, box, value: str, own_text: bool = False) -> None:
    """Pick `value` from a dropdown widget, typing to filter if the list loads on typing. own_text: when it isn't among the
    suggestions, leave it typed in the box."""
    if not frame.locator(OPTIONS).filter(visible=True).count():  # not already open from reading its options
        run_log.log("FORM", "click", target="dropdown")
        _open(box)
    texts = _visible_texts(frame)
    if texts and (own_text or pick_option(value, texts) is None):   # a long list that shows the rest as you type
        texts = search_combobox(frame, box, value)
    if not texts:
        texts = search_combobox(frame, box, value)
    if own_text:   # only exactly your address: the same street is in other cities too
        chosen = next((t for t in texts if normalize(t) == normalize(value)), None)
    else:
        chosen = pick_option(value, texts) if texts else None
    if not chosen and own_text:
        box.fill(value, timeout=2000)
        box.press("Tab")   # leaves the box, which closes the suggestions
        frame.wait_for_timeout(300)
        if box.input_value(timeout=2000).strip() != value.strip():
            raise ValueError("the site only takes one of its own suggestions")
        run_log.log("FORM", "typed, not one of the suggestions", suggestions=len(texts))
        return
    if not texts:
        raise ValueError("no options appeared")
    if not chosen:   # never guess: the first option could be the wrong city or school
        raise ValueError(f"none of the options is {value!r}")
    run_log.log("FORM", "choose option", option=chosen)
    texts = _visible_texts(frame)
    option = frame.locator(OPTIONS).filter(visible=True).nth(texts.index(chosen))   # that exact one, not one containing it
    try:
        option.click(timeout=2000)
    except Exception as e:   # drawn outside the part of the page you see: type it and press Enter
        run_log.log("FORM", "option out of reach, typing it", error=type(e).__name__)
        if search_combobox(frame, box, chosen) != [chosen]:   # Enter only when it is the one thing it can choose
            raise ValueError(f"{chosen!r} could not be chosen") from e
        box.press("Enter")
        box.press("Tab")   # some only keep the choice once you leave the box
        frame.wait_for_timeout(400)
        shown = box.evaluate(SHOWN_JS, timeout=2000) or box.input_value(timeout=2000)
        if normalize(shown) != normalize(chosen):   # what the widget shows as chosen, not what was typed
            raise ValueError(f"{chosen!r} could not be chosen") from e
