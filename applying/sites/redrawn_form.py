"""Keeps going when a site redraws its form while it is being filled.

Some sites (Ashby, for one) read the resume you upload and then build the form again. The boxes that were listed are
gone, and what was typed into them may be gone too. When that happens the form is listed again, the answers that were
wiped are put back, and filling goes on with the fields that are left.
"""

from collections import Counter

from applying.answers.education import mark_education
from applying.answers.matching import question_key
from applying.answers.work_history import mark_work
from applying.sites.dropdowns import set_field
from applying.sites.form_scan_js import SCAN_JS
from applying.sites.phone_box import only_country_code
from runtime import run_log

MAX_REDRAWS = 6       # after this many, what is left is listed for you
SETTLE_MS = 1000      # how long the form must stay the same before it is listed again
SETTLE_MAX_MS = 8000


class Redrawn(Exception):
    """A field disappeared while it was being filled."""


def scan(frame) -> list[dict]:
    """The form's fields, as mark_fields leaves them."""
    return mark_fields(frame.evaluate(SCAN_JS))


def mark_fields(fields: list[dict]) -> list[dict]:
    """Say which fields belong to an education or work history block. A question that is there more than once gets a number (nth)
    and the ids of all of them (same), so each one can have its own answer. Also used by the Firefox extension (autofill/)."""
    fields = mark_work(mark_education(fields))
    asked = [f for f in fields if f["kind"] != "file" and f["label"]]
    times, seen = Counter(question_key(f["label"]) for f in asked), Counter()
    for f in asked:
        key = question_key(f["label"])
        if times[key] > 1:
            seen[key] += 1
            f["nth"] = seen[key]
            f["same"] = [o["id"] for o in asked if question_key(o["label"]) == key]
    return fields


def is_gone(frame, f: dict) -> bool:
    """True when the box this field was found in is no longer on the page."""
    try:
        return frame.locator(f'[data-aj="{f["id"]}"]').count() == 0
    except Exception:
        return False


def _with_keys(fields: list[dict]) -> list[tuple]:
    """Each field with a name that survives a redraw: its kind, its question, and which one of those it is."""
    seen, out = {}, []
    for f in fields:
        base = (f["kind"], f["label"])
        seen[base] = seen.get(base, 0) + 1
        out.append(((*base, seen[base]), f))
    return out


def _settle(frame) -> None:
    """Wait until the number of boxes stops changing."""
    count_js = "() => document.querySelectorAll('input, select, textarea').length"
    waited, same, last = 0, 0, None
    while waited < SETTLE_MAX_MS and same < SETTLE_MS:
        now = frame.evaluate(count_js)
        same = same + 250 if now == last and now else 0
        last = now
        frame.wait_for_timeout(250)
        waited += 250


def no_file(frame, f: dict, name: str) -> bool:
    """True when the box is empty and the form doesn't show the file's name beside it (some sites empty the box but keep the file)."""
    return frame.locator(f'[data-aj="{f["id"]}"]').evaluate("""(box, name) => {
        if (box.files.length) return false;
        for (let e = box.parentElement, i = 0; e && i < 5 && e.querySelectorAll('input, select, textarea').length <= 1; e = e.parentElement, i++)
            if ((e.innerText || '').includes(name)) return false;
        return true; }""", name)


def _put_back(frame, f: dict, entry: dict, report) -> None:
    """The site wiped an answer that was already given: give it again."""
    try:
        set_field(frame, f, entry["value"])
        run_log.log("FORM", "filled again: the site had cleared it", field=f["label"])
    except Exception as e:
        run_log.log("FORM", "could not fill it again", field=f["label"], error=type(e).__name__)
        report.attention.append((entry["label"], "the site cleared this answer and it could not be filled again"))


def fill_all(frame, fields: list[dict], fill_one, report) -> None:
    """Call fill_one(field) for every field, listing the form again whenever the site redraws it."""
    done: dict[tuple, dict | None] = {}   # field -> its answer (None = skipped, uploaded or left for you)
    unlisted: dict[tuple, tuple] = {}     # filled without an entry: the cover letter text, ticked boxes
    uploads: dict[tuple, str] = {}        # file box -> the file attached to it
    keyed, redraws = _with_keys(fields), 0
    while True:
        redrawn = False
        for key, f in keyed:
            if key in done:
                continue
            if is_gone(frame, f):
                redrawn = True
                break
            before, filled, uploaded = len(report.entries), len(report.filled), len(report.uploaded)
            try:
                fill_one(f)
            except Redrawn:
                redrawn = True
                break
            done[key] = report.entries[-1] if len(report.entries) > before else None
            if done[key] is None and len(report.filled) > filled:
                unlisted[key] = report.filled[-1]
            if len(report.uploaded) > uploaded:
                uploads[key] = None if key in uploads else report.uploaded[-1]   # None = attached twice: that is enough
        if not redrawn:
            if report.uploaded:
                _settle(frame)   # a site that reads the resume may still be about to change the form
            redrawn = any(is_gone(frame, f) for _key, f in keyed)
        if not redrawn:
            _check_text_boxes(frame, report)
            break
        redraws += 1
        if redraws > MAX_REDRAWS:
            for key, f in keyed:
                if key not in done:
                    report.attention.append((f["label"] or "(unlabeled field)", "the form kept changing while it was being filled"))
            break
        _settle(frame)
        keyed = _with_keys(scan(frame))
        run_log.log("FORM", "the site redrew the form: listed again", fields=len(keyed), time=redraws)
        _refresh(frame, keyed, done, unlisted, uploads, report)


def _refresh(frame, keyed: list[tuple], done: dict, unlisted: dict, uploads: dict, report) -> None:
    """Point the answers already given at the new boxes, and put back the ones the redraw wiped."""
    for key, f in keyed:
        entry = done.get(key)
        if key in unlisted and not f["value"]:
            report.filled.remove(unlisted.pop(key))   # wiped: let fill_one do it again
            del done[key]
            continue
        if uploads.get(key) and f["required"] and no_file(frame, f, uploads[key]):
            report.uploaded.remove(uploads[key])
            del done[key]
            continue
        if entry is None:
            for blank in report.blanks:
                if (blank["kind"], blank["label"]) == (f["kind"], f["label"] or "(unlabeled field)"):
                    blank["f"] = f
            continue
        entry["f"] = f
        if not f["value"] or only_country_code(f):
            _put_back(frame, f, entry, report)


def _check_text_boxes(frame, report) -> None:
    """Some sites empty the boxes without building new ones: put back any typed answer that is gone."""
    for entry in report.entries:
        if entry["kind"] not in ("text", "textarea"):
            continue
        try:
            value = frame.locator(f'[data-aj="{entry["f"]["id"]}"]').input_value(timeout=1000)
        except Exception:
            continue
        if not value.strip():
            _put_back(frame, entry["f"], entry, report)
