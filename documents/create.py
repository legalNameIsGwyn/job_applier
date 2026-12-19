"""Makes the documents for one job: a tailored resume, a cover letter (.docx) and notes.txt, in one folder.

The local Ollama model only chooses WHAT to emphasize (summary wording, skill order, which projects to show) and writes
the cover letter body. Everything else (employers, titles, dates, education, bullet text) is copied verbatim from
resume.json, so the resume cannot contain invented experience.

Output goes to the applications folder (APPLICATIONS_DIR in config/settings.py), one subfolder per job. Always read the
cover letter before sending it. From the command line:  python -m documents  (documents/__main__.py).
"""

import shutil
from pathlib import Path

from config.settings import COVER_LETTER_FILENAME, NOTES_FILENAME, RESUME_FILENAME
from documents.bridges import bridge_line, review_bridges, suggest_bridges
from documents.cover_letter import write_cover_letter
from documents.docx_builders import build_cover_letter, build_resume
from documents.fallback_summary import choose_summary
from documents.modes import choose_mode, MODE_COLORS
from documents.naming import job_folder, name_fields, OUTPUT_DIR, render_name
from documents.notes_file import notes_text
from documents.tailor_resume import tailor_resume
from scoring.resume_loader import load_resume
from views import ui


def create_application(job: dict, out_root: Path = OUTPUT_DIR, force: bool = False,
                       mode: str | None = None, review: bool = False, ask=ui.ask) -> Path | None:
    """Create the resume, cover letter (.docx) and notes.txt for one job.

        mode: standard | bridge | boilerplate | auto; None uses TAILOR_MODE. review: check each bridge line yourself first.
        ask: how the review questions are asked (find.py passes one where Ctrl-C abandons the job).

    Returns the folder, or None if it already existed (and force is False).
    """
    folder = job_folder(job, out_root)
    if folder.exists() and not force:
        ui.decision("skip", f"skipped: already exists ({folder.name})")
        return None

    resume = load_resume()
    own_name, own_summary = choose_summary(job["title"], resume)
    resume = {**resume, "summary": own_summary}   # a copy: load_resume() is cached
    # File names come from resume.json + the templates in config/settings.py. Render them first,
    # so a typo in a template fails immediately, before any model time is spent.
    fields = name_fields(resume, job)
    resume_file = f"{render_name(RESUME_FILENAME, fields)}.docx"
    letter_file = f"{render_name(COVER_LETTER_FILENAME, fields)}.docx"

    mode, why = choose_mode(job, mode)
    bridges = []
    if mode == "bridge":
        try:
            bridges = suggest_bridges(job, resume)
        except Exception as e:
            ui.decision("warn", f"bridge: could not propose bridge lines ({e}); writing the standard letter")
        if review and bridges:
            bridges = review_bridges(bridges, ask=ask)
    ui.say("mode", f"{mode} ({why})", MODE_COLORS.get(mode))
    for b in bridges:
        bridge_line(b)
    if mode == "bridge" and not bridges:
        ui.say("bridge", "nothing on the resume honestly connects to this job's gaps, so the standard letter is used", "gray")

    tailored = tailor_resume(job, resume, mode, bridges)
    paragraphs, warnings = write_cover_letter(job, resume, mode, bridges)

    is_new_folder = not folder.exists()
    folder.mkdir(parents=True, exist_ok=True)
    try:
        page_warning = build_resume(resume, tailored, folder / resume_file)
        if page_warning:
            warnings.append(page_warning)
        build_cover_letter(resume, job, paragraphs, folder / letter_file)
    except Exception:
        if is_new_folder:  # don't leave a half-built folder that later runs would treat as done
            shutil.rmtree(folder, ignore_errors=True)
        raise

    own_used = mode == "boilerplate" or tailored["summary_fallback"]
    summary_used = f"your own ({own_name})" if own_used else "written for this job"
    notes = notes_text(job, resume, mode, why, paragraphs, bridges, warnings, summary_used)
    (folder / NOTES_FILENAME).write_text(notes, encoding="utf-8")
    ui.decision("ok", f"created: {folder.name}")
    for w in warnings:
        ui.decision("warn", f"check: {w}")
    return folder
