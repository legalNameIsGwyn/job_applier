"""What to put in each field of the open form, by the same rules as apply.py (applying/sites/standard_form.py).

The extension lists the fields and fills them; every decision is made here. Nothing is asked or remembered, and long questions
are only listed here: autofill/drafts.py writes their answers.
"""

import re

from applying.answers.engine import Answerer
from applying.answers.matching import label_key, normalize, pick_option
from applying.answers.education import unclear_date
from applying.answers.ssn import hidden, is_ssn
from applying.answers.work_history import blocks_missing
from applying.park_reasons import Blocked
from applying.sites.dropdowns import ADDRESS
from applying.sites.phone_box import asks_for_code, only_country_code, with_country_code
from applying.sites.redrawn_form import mark_fields
from config.answers import ANSWER_RULES, NEVER_ANSWER
from config.apply_settings import ANSWER_OPTIONAL_FIELDS, DRAFT_FREE_TEXT, LEARNED_ANSWERS_FILE
from runtime import run_log

KINDS = {"text", "textarea", "select", "radio", "checkboxes", "buttons", "combobox", "checkbox", "file"}
CHOICES = {"select", "radio", "checkboxes", "buttons"}
ABOUT_THE_JOB = ("@SALARY", "@WORKED_HERE")   # wrong without the posting: its pay, and which company is asking
OTHER_FILE = re.compile(r"photo|picture|image|avatar|headshot|video|transcript|portfolio|certificat|licen[cs]e|reference|sample")
MOST_SEARCHES = 6   # in one dropdown


class Look(Exception):
    """A dropdown must be opened (text None) or searched for a text first: its choices are only known on the page."""

    def __init__(self, text: str | None = None):
        super().__init__(text)
        self.text = text


class Draft(Exception):
    """A long question for the model: nothing else answers it."""


def _to_draft(_question: str) -> str:
    raise Draft()


def _saved_as(f: dict) -> str | None:
    """The name your own answer to this question is saved under, as the answer engine looks it up. None when it only fits this
    one form: long answers, dates and jobs of your work history, a question that is there twice, or one about this employer."""
    label, section = f["label"], f.get("section")
    rule = _rule(label)
    if f["kind"] in ("file", "checkbox") or (f["kind"] == "textarea" and rule != "@ASK") or section == "work" or f.get("nth") or not label_key(label) or is_ssn(label) \
            or unclear_date(label, section) or re.search(NEVER_ANSWER, label, re.IGNORECASE) or rule == "@LEFT" or rule in ABOUT_THE_JOB:
        return None
    return f"education {label_key(label)}" if unclear_date(label, None) else label_key(label)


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
                           beside=str(f.get("beside") or "")[:600], opened=bool(f.get("opened")),
                           searched={str(k): [str(o) for o in v] for k, v in (f.get("searched") or {}).items()}))
    return fields


def _rule(label: str) -> str | None:
    """The answer of the first rule for this question, when it is one text."""
    rule = next((answer for pattern, answer in ANSWER_RULES if re.search(pattern, label, re.IGNORECASE)), None)
    return rule if isinstance(rule, str) else None


def _document(f: dict, resume_given: bool) -> str | None:
    """"resume" or "letter" when that belongs in this field, as apply.py decides it: the first file box gets the resume."""
    label = f["label"].lower()
    if f["kind"] == "textarea":
        return "letter" if "cover letter" in label else None
    if "cover" in label:
        return "letter"
    named = bool(re.search(r"resume|\bcv\b", label))
    return "resume" if named or not (resume_given or OTHER_FILE.search(label)) else None


def _dropdown(f: dict, answerer: Answerer) -> dict | None:
    """Like _one, for a dropdown the site draws itself. Raises Look when the page has to show more of its choices first."""
    if re.search(NEVER_ANSWER, f["label"], re.IGNORECASE):
        return dict(why="left for you (legal statement)")
    if not f["opened"]:
        raise Look()

    def search(text: str) -> list[str]:
        if text not in f["searched"] and len(f["searched"]) < MOST_SEARCHES:
            raise Look(text)
        return f["searched"].get(text, [])

    value, source = answerer.answer({**f, "search": search})
    if not value:
        return dict(why="required, no answer") if f["required"] else None
    told = dict(source=source, shown=value)
    if ADDRESS.search(f["label"]):   # these only suggest: exactly your address, or what you would type yourself
        same = next((o for o in search(value) if normalize(o) == normalize(value)), None)
        return dict(told, option=same, typed=value) if same else dict(told, value=value)
    for typed, options in (("", f["options"]), *f["searched"].items()):
        if value in options:
            return dict(told, option=value, typed=typed)
    found = pick_option(value, search(value))
    if found:
        return dict(told, option=found, typed=value, shown=found)
    return dict(why=f"none of its choices is {value!r}" if f["options"] or f["searched"].get(value) else "its choices couldn't be read")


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
        needed = needed or ANSWER_OPTIONAL_FIELDS or (f.get("section") == "work" and f["job"]["required"])
        if not needed:
            return None
    needed = needed or bool(country_code)
    if not known_job and needed and f.get("section") != "work" and _rule(label) in ABOUT_THE_JOB:
        return dict(why="depends on the job, and this one isn't in your database")
    if kind == "combobox":
        return _dropdown(f, answerer)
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


def _wants_a_job(fields: list[dict], add_job: dict, resume: dict) -> bool:
    """Does the form ask for your work history, with fewer places than you have jobs? (applying/sites/job_blocks.py)"""
    work = [f for f in fields if f.get("section") == "work"]
    asked = any(f["job"]["required"] for f in work) if work else bool(add_job.get("needed"))
    return bool(add_job.get("button")) and asked and blocks_missing(resume, fields) > 0


def make_plan(raw_fields, job: dict | None, resume: dict, learned_file=LEARNED_ANSWERS_FILE, add_job: dict | None = None) -> dict:
    """What the extension does next:

    fill     [{id, label, source, shown, and value, index, or option with what to type to find it}], in page order
    needs    [{id, label, why, save_as}]: what is left for you. save_as: the name to save your answer under, when it fits other forms too
    drafts   [{id, label, max}]: long questions the model can answer
    look     {id, text}: a dropdown to open (text None) or search, after which it asks again. Or None
    files    [{id, label, which: "resume" or "letter", required, text}]: where the job's documents go (text: a box for the letter's words)
    add_job  True: press the form's own "Add Work Experience" first, and ask again
    """
    fields = mark_fields(read_fields(raw_fields))
    if isinstance(add_job, dict) and _wants_a_job(fields, add_job, resume):
        return dict(fill=[], needs=[], drafts=[], files=[], look=None, add_job=True)
    answerer = Answerer(resume, job or {}, learned_file=learned_file, ask_unknown=False, draft_free_text=DRAFT_FREE_TEXT, drafter=_to_draft)
    plan = dict(fill=[], needs=[], drafts=[], files=[], look=None, add_job=False)
    resume_given = False
    for f in sorted(fields, key=lambda f: int(f["id"])):
        which = _document(f, resume_given) if f["kind"] in ("file", "textarea") else None
        if which:
            resume_given = resume_given or which == "resume"
            if not f["value"]:
                plan["files"].append(dict(id=f["id"], label=f["label"], which=which, required=f["required"], text=f["kind"] == "textarea"))
            continue
        try:
            found = _one(f, answerer, job is not None)
        except Look as look:   # one at a time: what you choose in the first can change the next (country, then state)
            plan["look"] = plan["look"] or dict(id=f["id"], text=look.text)
            continue
        except Draft:
            plan["drafts"].append(dict(id=f["id"], label=f["label"], max=f["max"]))
            continue
        except (Blocked, ValueError, KeyError, TypeError) as e:   # one bad field must not stop the rest
            found = dict(why=" ".join(str(e).split())[:200] or type(e).__name__)
            run_log.log("ERROR", "autofill field", field=f["label"], error=type(e).__name__)
        if found:
            entry = dict(id=f["id"], label=f["label"] or "(unlabeled field)", **found)
            if "why" in found:
                entry["save_as"] = _saved_as(f)
            plan["needs" if "why" in found else "fill"].append(entry)
    return plan
