"""Putting a value into one scanned field: text, select, radio and the dropdown widgets many sites build themselves."""

from applying.answers.matching import pick_option
from runtime import run_log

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
    texts = [t.strip() for t in frame.locator(OPTIONS).filter(visible=True).all_inner_texts()]
    if not texts:
        try:
            run_log.log("FORM", "type into dropdown", value=value)
            box.fill(value)  # a type-to-search box (not available on button dropdowns)
        except Exception as e:
            run_log.log("FORM", "dropdown can't be typed into", error=type(e).__name__)
        frame.wait_for_timeout(500)
        texts = [t.strip() for t in frame.locator(OPTIONS).filter(visible=True).all_inner_texts()]
    chosen = pick_option(value, texts) or (texts[0] if texts else None)
    if not chosen:
        raise ValueError("no options appeared")
    run_log.log("FORM", "choose option", option=chosen)
    frame.locator(OPTIONS).filter(has_text=chosen).filter(visible=True).first.click(timeout=2000)
