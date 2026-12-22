"""The resume and cover letter for the open form, ready to send to the extension."""

import base64
from pathlib import Path

from config.settings import COVER_LETTER_FILENAME, RESUME_FILENAME
from db.job_queries import job_state
from documents.create import create_application
from documents.modes import choose_mode
from documents.naming import job_folder, name_fields, render_name
from runtime import run_lock
from scoring.resume_loader import load_resume
from sheet.job_rows import add_job_row


def _letter_text(path: Path) -> str:
    from docx import Document
    return "\n\n".join(p.text for p in Document(str(path)).paragraphs if p.text.strip())


def documents(job_url: str, say) -> dict:
    """{"resume": {"name", "data"}, "letter": {"name", "data", "text"}}. Made first when the job has none; those it has are used as they are."""
    load_resume.cache_clear()   # an edit of resume.json counts at once
    job = job_state(job_url)
    folder = job_folder(job)
    if not folder.exists():
        say("Making the resume and cover letter")
        create_application(job)
        if not run_lock.holders():   # a run writes the sheet too. Without a row now, find.py adds it later
            add_job_row(job, folder.name, choose_mode(job)[0])
    fields, out = name_fields(load_resume(), job), {}
    for which, template in (("resume", RESUME_FILENAME), ("letter", COVER_LETTER_FILENAME)):
        path = folder / f"{render_name(template, fields)}.docx"
        if path.is_file():
            out[which] = dict(name=path.name, data=base64.b64encode(path.read_bytes()).decode("ascii"))
            if which == "letter":
                out[which]["text"] = _letter_text(path)
    if not out:
        raise ValueError(f"the folder {folder.name} has no documents in it")
    return out
