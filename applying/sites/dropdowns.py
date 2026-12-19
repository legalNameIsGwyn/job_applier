"""Putting a value into one scanned field: text, select, radio and the dropdown widgets many sites build themselves."""

from applying.answers.matching import pick_option
from runtime import run_log

SEARCH_MAX_MS = 4000      # how long a dropdown gets to find what was typed
FIELD_TIMEOUT_MS = 8000   # a box that can't be filled by then won't be
OPTIONS = '[role="option"], [role="listbox"] li'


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
        target = loc(f["option_ids"][index])
        try:
            target.check(force=True, timeout=2000)
        except Exception:
            target.locator("xpath=ancestor::label[1]").click(timeout=2000)
    elif kind == "checkboxes":   # one question, several boxes: tick the one that fits
        box = loc(f["option_ids"][f["options"].index(value)])
        try:
            box.check(force=True, timeout=2000)
        except Exception:
            box.locator("xpath=ancestor::label[1]").click(timeout=2000)
        if not box.is_checked():
            raise ValueError("the box did not stay ticked")
    elif kind == "buttons":
        button = loc(f["option_ids"][f["options"].index(value)])
        button.click(timeout=FIELD_TIMEOUT_MS)
        frame.wait_for_timeout(150)
        if button.get_attribute("aria-pressed", timeout=2000) != "true":
            raise ValueError("the button did not stay chosen")
    elif kind == "combobox":
        _choose_combobox(frame, loc(f["id"]), value)


def open_combobox_options(frame, box) -> list[str]:
    """Open a dropdown widget and read its choices (empty if it loads them as you type)."""
    try:
        box.click(timeout=2000)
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


def _choose_combobox(frame, box, value: str) -> None:
    """Pick `value` from a dropdown widget, typing to filter if the list loads on typing."""
    if not frame.locator(OPTIONS).filter(visible=True).count():  # not already open from reading its options
        run_log.log("FORM", "click", target="dropdown")
        box.click(timeout=2000)
    texts = _visible_texts(frame)
    if texts and pick_option(value, texts) is None:   # a long list that shows the rest as you type
        texts = search_combobox(frame, box, value)
    if not texts:
        texts = search_combobox(frame, box, value)
    if not texts:
        raise ValueError("no options appeared")
    chosen = pick_option(value, texts)
    if not chosen:   # never guess: the first option could be the wrong city or school
        raise ValueError(f"none of the options is {value!r}")
    run_log.log("FORM", "choose option", option=chosen)
    texts = _visible_texts(frame)
    frame.locator(OPTIONS).filter(visible=True).nth(texts.index(chosen)).click(timeout=2000)   # that exact one, not one containing it
