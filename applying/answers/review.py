"""A second look at the answers the form filler chose, by the local model, before you are asked to review the form.

fill_form() calls review_page() once per page, after the page is filled. The model reads every answer next to the question,
your resume and the posting, and lists the ones that are clearly wrong: an option that doesn't mean what the answer says,
a value that contradicts your resume, a claim the resume doesn't support, or a required question left blank that your resume
answers. ANSWER_REVIEW (config/apply_settings.py) says what happens to each one:

    "off"      no review
    "flag"     show it as a remark with the form and change nothing (it never stops or parks the job)
    "replace"  put the model's suggestion in the field (flagged instead when there is no usable suggestion)
    "ask"      show it and let you keep the answer, accept the suggestion or type your own (--full-auto: same as "flag")

Answers you typed yourself are not reviewed. A review that fails (model down, bad reply) never stops the form.
"""

import config.apply_settings as _cfg
from applying.answers.matching import CHOICE_KINDS, pick_option
from runtime.run_mode import full_auto
from applying.report import REVIEW
from applying.run.notify import ping
from applying.sites.dropdowns import set_field
from scoring.resume_loader import resume_facts
from config.settings import DESCRIPTION_CHARS_WRITING
from runtime import run_log
from console.colors import paint
from console.layout import INDENT
from views import ui

MODES = ("off", "flag", "replace", "ask")
REVIEWED_SOURCES = ("rule", "learned", "draft")   # what you typed yourself ("asked") is not second-guessed


def review_mode() -> str:
    mode = str(getattr(_cfg, "ANSWER_REVIEW", "flag")).strip().lower()
    if mode not in MODES:
        raise SystemExit(f"[SETTINGS] ANSWER_REVIEW must be one of {', '.join(MODES)} (got {mode!r}) in config/apply_settings.py")
    return mode


def _line(i: int, label: str, kind: str, options: list, value: str | None = None, source: str = "") -> str:
    shown = " ".join(label.split())[:200]
    text = f"[{i}] ({kind}) QUESTION: {shown}\n"
    text += f"    ANSWER: {' '.join(value.split())[:400]!r} (from {source})" if value is not None else "    ANSWER: (left blank)"
    if options:
        text += "\n    OPTIONS: " + " | ".join(options[:30])
    return text


def build_prompt(job: dict, resume: dict, values: dict, items: list[dict]) -> str:
    lines = [_line(n, it["label"], it["kind"], it["options"], it.get("value"), it.get("source", "")) for n, it in enumerate(items)]
    basics = "\n".join(f"{k}: {v}" for k, v in values.items() if v and isinstance(v, str))[:1500]
    return (
        "You are checking the answers a program filled into a job application form for "
        f"{resume.get('name', 'the applicant')}. Find the answers that are clearly wrong.\n\n"
        f"JOB: {job.get('title', '')} at {job.get('company', '')}\n"
        f"{(job.get('description') or '')[:DESCRIPTION_CHARS_WRITING]}\n\n"
        f"APPLICANT'S BASIC DETAILS:\n{basics}\n\nRESUME FACTS (the only true facts about the applicant):\n{resume_facts(resume)}\n\n"
        "FORM ANSWERS:\n" + "\n".join(lines) + "\n\n"
        "An answer is wrong when it (a) does not answer the question that was asked, (b) contradicts the details or the "
        "resume, (c) is an option that does not mean what the applicant's facts say (for example 'No' where the facts say yes), "
        "(d) claims something the resume does not support, or (e) is blank although the details or resume answer the question. "
        "Most answers are fine: list ONLY clear problems, and when unsure do not list it.\n"
        'For each problem give "index" (the number in brackets), "problem" (one short sentence) and "suggestion": for a '
        "choice question exactly one of its OPTIONS; for a text question the corrected answer in first person using only the facts "
        "above; an empty string when the facts give no honest answer.\n"
        'Reply as JSON: {"problems": [{"index": 0, "problem": "...", "suggestion": "..."}]}'
    )


SCHEMA = {"type": "object",
          "properties": {"problems": {"type": "array", "items": {
              "type": "object",
              "properties": {"index": {"type": "integer"}, "problem": {"type": "string"}, "suggestion": {"type": "string"}},
              "required": ["index", "problem", "suggestion"]}}},
          "required": ["problems"]}


def find_problems(job: dict, resume: dict, values: dict, items: list[dict], ask_model) -> list[dict]:
    """The items the model says are wrong: [{item, problem, suggestion}]. suggestion is None unless it is usable
    (an exact option for a choice question, some text for a text question)."""
    reply = ask_model(build_prompt(job, resume, values, items), SCHEMA)
    found, seen = [], set()
    for p in reply.get("problems") or []:
        try:
            index = int(p.get("index"))
        except (TypeError, ValueError):
            continue
        if not 0 <= index < len(items) or index in seen:
            continue
        seen.add(index)
        item, suggestion = items[index], str(p.get("suggestion") or "").strip()
        if item["kind"] in CHOICE_KINDS:
            suggestion = pick_option(suggestion, item["options"]) if suggestion and item["options"] else None
        suggestion = suggestion or None
        if suggestion is not None and item.get("value") is not None and " ".join(suggestion.split()) == " ".join(item["value"].split()):
            continue   # "wrong" but the suggestion is the same answer: nothing to say
        found.append({"item": item, "problem": " ".join(str(p.get("problem") or "").split())[:200] or "looks wrong", "suggestion": suggestion})
    return found


def _flag(report, item: dict, problem: str, suggestion: str | None) -> None:
    why = f"{REVIEW}{problem}" + (f" (suggested: {suggestion[:80]})" if suggestion else "")
    report.doubts.append((item["label"], why))   # a remark: it is shown with the form, and never stops or parks the job
    run_log.log("REVIEW", "flagged", field=item["label"], problem=problem, suggestion=suggestion)


def _replace(frame, report, item: dict, value: str) -> None:
    set_field(frame, item["f"], value)
    shown = value if len(value) <= 60 else value[:57] + "..."
    report.filled[:] = [e for e in report.filled if e[0] != item["label"]]
    report.filled.append((item["label"], shown, "review"))
    report.attention[:] = [a for a in report.attention if a[0] != item["label"]]   # a blank it filled no longer needs you
    run_log.log("REVIEW", "replaced", field=item["label"], value=shown)


def apply_verdicts(frame, report, problems: list[dict], mode: str, ask) -> None:
    attended = mode == "ask" and not full_auto()
    for p in problems:
        item, problem, suggestion = p["item"], p["problem"], p["suggestion"]
        try:
            if mode == "replace" and suggestion:
                _replace(frame, report, item, suggestion)
            elif attended:
                ui.show(f"{INDENT}{paint('review', 'orange', True)} {item['label'][:60]}")
                ui.show(f"{INDENT}  answer: {item.get('value') or '(blank)'}")
                ui.show(f"{INDENT}  problem: {problem}")
                if suggestion:
                    ui.show(f"{INDENT}  suggestion: {suggestion}")
                ping()   # waiting for your choice
                reply = ask(f"{INDENT}  Enter = keep it" + (",  y = use the suggestion" if suggestion else "") + ",  or type your own answer: ").strip()
                if reply.lower() == "y" and suggestion:
                    _replace(frame, report, item, suggestion)
                elif reply:
                    _replace(frame, report, item, pick_option(reply, item["options"]) or reply if item["options"] else reply)
                elif item.get("value") is None:
                    _flag(report, item, problem, suggestion)   # kept blank: it still needs you
            else:
                _flag(report, item, problem, suggestion)
        except Exception as e:   # a replacement that did not take: say so and leave it to you
            _flag(report, item, f"{problem} (could not change it: {type(e).__name__})", suggestion)


def review_page(frame, answerer, report, ask_model=None) -> None:
    """Review one filled page and act on the result (ANSWER_REVIEW). Never raises."""
    mode = review_mode()
    if mode == "off":
        return
    cap = int(getattr(_cfg, "ANSWER_REVIEW_MAX_FIELDS", 40))
    items = [{**e, "value": e["value"]} for e in report.entries if e["source"] in REVIEWED_SOURCES and "shown" not in e]   # "shown": a private number
    items += [{**b, "value": None, "source": "blank"} for b in report.blanks]
    items = items[:cap]
    if not items:
        return
    try:
        if ask_model is None:
            from llm.ollama_client import ask_json as ask_model
        problems = find_problems(answerer.job, answerer.resume, answerer.values, items, ask_model)
        run_log.log("REVIEW", "checked", fields=len(items), problems=len(problems))
    except Exception as e:
        run_log.log("ERROR", "answer review failed", message=str(e))
        ui.show(f"{INDENT}(the answer review was skipped: {e})")
        return
    apply_verdicts(frame, report, problems, mode, answerer.ask)
