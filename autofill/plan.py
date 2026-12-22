"""What to put in each field of the open form, by the same rules as apply.py (applying/sites/standard_form.py).

The extension lists the fields and fills them; every decision is made here. Nothing is asked, drafted or remembered.
"""

import re

from applying.answers.engine import Answerer
from applying.answers.ssn import hidden, is_ssn
from applying.park_reasons import Blocked
from applying.sites.phone_box import asks_for_code, only_country_code, with_country_code
from applying.sites.redrawn_form import mark_fields
from config.answers import ANSWER_RULES
from config.apply_settings import LEARNED_ANSWERS_FILE
from runtime import run_log

KINDS = {"text", "textarea", "select", "radio", "checkboxes", "buttons", "combobox", "checkbox", "file"}
CHOICES = {"select", "radio", "checkboxes", "buttons"}
ABOUT_THE_JOB = ("@SALARY", "@WORKED_HERE")   # wrong without the posting: its pay, and which company is asking


def read_fields(raw) -> list[dict]:
    """The extension's list of fields with only what is expected in it. Raises ValueError when it isn't one."""
    if not isinstance(raw, list) or len(raw) > 1000:
        raise ValueError("fields must be a list")
    fields = []
    for f in raw:
        if not isinstance(f, dict) or f.get("kind") not in KINDS or not str(f.get("id", "")).isdigit():
            raise ValueError("a field is not in the expected form")
        longest = f.get("max")
        fields.append(dict(id=str(f["id"]), kind=f["kind"], label=str(f.get("label") or ""), required=bool(f.get("required")),
                           options=[str(o) for o in f.get("options") or []], value=str(f.get("value") or ""),
                           number=bool(f.get("number")), max=longest if isinstance(longest, int) else None,
                           beside=str(f.get("beside") or "")[:600]))
    return fields


def _needs_the_posting(label: str) -> bool:
    rule = next((answer for pattern, answer in ANSWER_RULES if re.search(pattern, label, re.IGNORECASE)), None)
    return isinstance(rule, str) and rule in ABOUT_THE_JOB


def _one(f: dict, answerer: Answerer, known_job: bool) -> dict | None:
    """{"value"...} to fill it, {"why"} when it needs you, None to leave it alone."""
    label, kind, needed = f["label"], f["kind"], f["required"]
    country_code = f["value"] if only_country_code(f) else ""   # "+1" in a phone box is not an answer yet
    if f["value"] and not country_code:
        return None
    if kind == "file":
        return dict(why="attach the file yourself") if needed else None
    if kind == "checkbox":
        return dict(why="a box to read and tick yourself") if needed else None
    if kind == "combobox":
        return dict(why="a dropdown the extension can't fill yet") if needed else None
    needed = needed or bool(country_code)
    if not known_job and needed and f.get("section") != "work" and _needs_the_posting(label):
        return dict(why="depends on the job, and this one isn't in your database")
    value, source = answerer.answer({**f, "required": needed})
    if source == "never":
        return dict(why="left for you (legal statement)")
    if not value:
        return dict(why="required, no answer") if needed else None
    if country_code or asks_for_code(f):
        value = with_country_code(country_code or "+1", value)
    if f["max"] and kind in ("text", "textarea") and len(value) > f["max"]:
        return dict(why=f"your answer is longer than the {f['max']} characters it takes")
    shown = hidden(value) if is_ssn(label) else value if len(value) <= 60 else value[:57] + "..."
    if kind in CHOICES:
        if value not in f["options"]:
            return dict(why="its choices couldn't be read")
        return dict(index=f["options"].index(value), source=source, shown=shown)
    return dict(value=value, source=source, shown=shown)


def make_plan(raw_fields, job: dict | None, resume: dict, learned_file=LEARNED_ANSWERS_FILE) -> dict:
    """{"fill": [{id, label, value or index, source, shown}], "needs": [{id, label, why}]} in page order."""
    fields = mark_fields(read_fields(raw_fields))
    answerer = Answerer(resume, job or {}, learned_file=learned_file, ask_unknown=False, draft_free_text=False)
    plan = dict(fill=[], needs=[])
    for f in sorted(fields, key=lambda f: int(f["id"])):
        try:
            found = _one(f, answerer, job is not None)
        except (Blocked, ValueError, KeyError, TypeError) as e:   # one bad field must not stop the rest
            found = dict(why=" ".join(str(e).split())[:200] or type(e).__name__)
            run_log.log("ERROR", "autofill field", field=f["label"], error=type(e).__name__)
        if found:
            entry = dict(id=f["id"], label=f["label"] or "(unlabeled field)", **found)
            plan["needs" if "why" in found else "fill"].append(entry)
    return plan
