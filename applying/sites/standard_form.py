"""Fills a job application form in a Playwright page. It never clicks Submit itself (applying/submit/ does, when allowed).

Works on ordinary HTML forms (Greenhouse, Lever and Ashby all use them): it scans every field,
works out each field's question from its label, asks applying/answers/engine.py for an answer, and
fills it. Fields it can't answer are left empty and reported so you can finish them by hand.
"""

import re
from pathlib import Path

from applying import question_pictures
from applying.answers.engine import Answerer
from applying.answers.matching import question_key
from applying.answers.review import review_page
from applying.answers.ssn import hidden, is_ssn
from applying.park_reasons import Blocked, UNKNOWN_QUESTION
from applying.report import BOX_LEFT, DRAFTED, Report, set_doubts_aside
from applying.sites.dropdowns import close_dropdown, open_combobox_options, search_combobox, set_field, tick as tick_box
from applying.sites.form_scan_js import BESIDE_JS
from applying.sites.job_blocks import add_job_blocks
from applying.sites.phone_box import asks_for_code, only_country_code, type_number, with_country_code
from applying.sites.redrawn_form import Redrawn, fill_all, is_gone, no_file, scan
from applying.submit import checkbox_rules, policy
from runtime import pacing, run_log
from runtime.run_mode import approving, full_auto


def _letter_text(path: Path | None) -> str:
    if not path or not path.exists():
        return ""
    try:
        from docx import Document
        text = "\n\n".join(p.text for p in Document(str(path)).paragraphs if p.text.strip())
        run_log.log("FORM", "cover letter read", file=path.name, characters=len(text))
        return text
    except Exception as e:
        run_log.log("FORM", "cover letter not read", file=path.name, error=type(e).__name__)
        return ""


def _which_one(f: dict) -> dict:
    """For a question that is there more than once: its number, and what is next to it."""
    return dict(nth=f["nth"], beside=(f.get("beside") or "")[:200]) if f.get("nth") else {}


def fill_form(frame, answerer: Answerer, resume_file: Path | None, letter_file: Path | None) -> Report:
    """Fill every field we can. Returns what was filled and what needs you."""
    report = Report()
    resume_done = False
    letter_text = _letter_text(letter_file)
    fields = add_job_blocks(frame, scan(frame), answerer.resume)
    run_log.log("FORM", "scan", fields=len(fields), resume=resume_file.name if resume_file else None,
               cover_letter=letter_file.name if letter_file else None)

    def need(label_: str, why: str) -> None:
        report.attention.append((label_, why))
        run_log.log("FORM", "needs you", field=label_, why=why)

    def loc(field_id: str):
        return frame.locator(f'[data-aj="{field_id}"]')

    def fill_one(f: dict) -> None:
        nonlocal resume_done
        label, kind = f["label"] or "(unlabeled field)", f["kind"]
        try:
            if kind == "file":
                lowered = f["label"].lower()
                is_letter = "cover" in lowered
                path = letter_file if is_letter else resume_file
                if path and not no_file(frame, f, path.name):   # from an earlier pass over this page
                    run_log.log("FORM", "skip", field=label, why="the file is already attached")
                    resume_done = resume_done or not is_letter
                    return
                if path and path.exists() and (is_letter or not resume_done or re.search(r"resume|cv", lowered)):
                    loc(f["id"]).set_input_files(str(path))
                    report.uploaded.append(path.name)
                    report.documents.append(path)
                    run_log.log("FORM", "upload", field=label, file=path.name)
                    resume_done = resume_done or not is_letter
                elif f["required"]:
                    need(label.strip(), "needs a file upload")
                return

            if kind == "checkbox":
                if f["required"]:
                    if f["value"]:
                        run_log.log("FORM", "skip", field=label, why="already ticked")
                        return
                    box_kind, tick = checkbox_rules.checkbox_decision(label)   # --full-auto and AUTO_TICK_BOXES decide
                    tick = tick or (answerer.job.get("given") or {}).get(question_key(label, f.get("nth"))) == "Yes"   # you said to, from Discord
                    if not tick:
                        need(label, BOX_LEFT)
                        return
                    try:
                        tick_box(frame, loc(f["id"]))
                    except Exception as e:
                        need(label, f"could not tick it ({type(e).__name__})")
                        return
                    report.filled.append((label, "ticked", "ticked"))
                    run_log.log("FORM", "ticked", field=label, box=box_kind)
                    pacing.field_pause(frame, full_auto())
                return

            country_code = f["value"] if only_country_code(f) else ""   # "+1" in a phone box is not an answer yet
            if f["value"] and not country_code:  # already filled in (pre-filled by the site, or by an earlier run)
                run_log.log("FORM", "skip", field=label, why="already filled in")
                return

            if kind == "textarea" and re.search(r"cover letter", label, re.IGNORECASE) and letter_text:
                loc(f["id"]).fill(letter_text)
                report.filled.append((label, "(your cover letter)", "file"))
                report.documents.append(letter_file)
                run_log.log("FORM", "filled", field=label, kind=kind, source="file", value="(your cover letter)")
                return

            if f.get("nth") or re.search(r"\bleav", label, re.IGNORECASE):   # which job, or which of them, is it about?
                f["beside"] = frame.evaluate(BESIDE_JS, {"id": f["id"], "same": f.get("same") or []})
            options, search = f["options"], None
            if kind == "combobox":
                options = open_combobox_options(frame, loc(f["id"]))
                searched = []
                search = lambda text: searched.append(text) or search_combobox(frame, loc(f["id"]), text)   # long lists show the rest as you type
            value, source = answerer.answer({"label": label, "kind": kind, "options": options, "search": search,
                                             "section": f.get("section"), "nth": f.get("nth"), "beside": f.get("beside") or "", "number": f.get("number"),
                                             "part": f.get("part"), "job": f.get("job"), "max": f.get("max"),
                                             "required": bool(f["required"] or country_code)})   # always give the number

            if kind == "combobox" and (value is None or value == ""):
                if searched:
                    search_combobox(frame, loc(f["id"]), "")   # don't leave what was typed to search in the box
                close_dropdown(frame)  # we opened it to read the choices; leave it closed
            if value is None:
                if f["required"] or source == "never":
                    why = "left for you (legal statement)" if source == "never" else "required, no answer"
                    need(label, why)
                    if source != "never":
                        report.blanks.append(dict(label=label, kind=kind, options=list(options), f=f))
                else:
                    run_log.log("FORM", "skip", field=label, why="optional, no answer")
                return
            if value == "":
                if f["required"]:  # a rule says "leave blank", but the site wants something here
                    need(label, "required, but resume.json has no value for it")
                    report.blanks.append(dict(label=label, kind=kind, options=list(options), f=f))
                else:
                    run_log.log("FORM", "skip", field=label, why="a rule says leave it blank")
                return

            if country_code or asks_for_code(f):
                value = with_country_code(country_code or "+1", value)
                run_log.log("FORM", "phone box with a country code", field=label, found=country_code or None)
                type_number(loc(f["id"]), value)
            else:
                set_field(frame, f, value)

            private = is_ssn(label)
            shown = hidden(value) if private else value if len(value) <= 60 else value[:57] + "..."
            report.filled.append((label, shown, source))
            report.entries.append(dict(label=label, kind=kind, options=list(options), value=value, source=source, f=f, **({"shown": shown} if private else {})))
            run_log.log("FORM", "filled", field=label, kind=kind, source=source, value=shown)
            pacing.field_pause(frame, full_auto())
            if source == "draft" and not policy.drafted_ok():   # AUTO_SUBMIT_DRAFTED = True trusts drafts in --full-auto
                need(label, DRAFTED)
        except Blocked as blocked:
            if blocked.reason != UNKNOWN_QUESTION:
                raise   # the job needs you: let the run park it instead of listing this as a field problem
            if kind == "combobox":
                close_dropdown(frame)
            need(label, "required, no answer")   # go on: the job parks after this page, with every question on it
            report.questions.append(dict(label=label, kind=kind, options=list(options), **_which_one(f)))
        except Exception as e:  # one bad field must not stop the rest
            if is_gone(frame, f):
                raise Redrawn() from e
            detail = " ".join(str(e).split())[:90]
            need(label, f"could not fill it ({type(e).__name__}: {detail})")
    fill_all(frame, fields, fill_one, report)
    review_page(frame, answerer, report)   # a second look at the answers (ANSWER_REVIEW); never stops the form
    if approving():
        set_doubts_aside(report)
    question_pictures.take(frame, report, answerer.job.get("job_url") or "")
    return report
