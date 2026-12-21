"""Collects what you need to apply to one parked job yourself: its documents, and your answers to copy. No page is opened.

The Discord bot starts it for a job that needs a sign-in:  python -m remote.what_you_need APPLICATION_ID --profile NAME [--make]
It is a program of its own because the resume belongs to the job's profile. It prints one last line of JSON:
{"documents": [paths], "answers": [[question, answer]], "history": text, "problem": ""}. --make also makes missing documents (the model
writes them, which takes a few minutes).
"""

import argparse
import json

from config.settings import COVER_LETTER_FILENAME, RESUME_FILENAME
from db.active_profile import select_profile
from db.apply_queries import parked_jobs
from db.remote import parked
from documents.naming import job_folder, name_fields, render_name
from remote.indeed_jobs import make_documents, usual_answers
from runtime import run_log
from scoring.resume_loader import load_resume


def history_text(resume: dict) -> str:
    """Your jobs and schools as text, one field on a line, in the order forms ask for them."""
    blocks = []
    for job in resume.get("experience") or []:
        lines = [f"{name}: {job[key]}" for name, key in (("Employer", "company"), ("Job title", "role"), ("Location", "location"),
                                                       ("Dates", "years"), ("Reason for leaving", "reason_for_leaving")) if job.get(key)]
        duties = [str(b) for b in job.get("bullets") or []] or [str(job.get("description") or "")]
        blocks.append("\n".join(lines + (["Duties:", *duties] if any(duties) else [])))
    for school in resume.get("education") or []:
        if isinstance(school, dict):
            blocks.append("\n".join(f"{name}: {school[key]}" for name, key in (("School", "school"), ("Degree", "degree"), ("Dates", "years")) if school.get(key)))
    return "\n\n".join(b for b in blocks if b)


def existing_documents(job: dict) -> list[str]:
    folder, fields = job_folder(job), name_fields(load_resume(), job)
    files = [folder / f"{render_name(name, fields)}.docx" for name in (RESUME_FILENAME, COVER_LETTER_FILENAME)]
    return [str(f) for f in files if f.exists()]


def collect(app_id: int, make: bool = False) -> dict:
    found = next(iter(parked(app_id)), None)
    job = next(iter(parked_jobs(found["job_url"])), None) if found else None
    if job is None:
        return dict(documents=[], answers=[], history="", problem="the job isn't on the parked list any more")
    files, problem = make_documents(job) if make else (existing_documents(job), "")
    return dict(documents=files, answers=usual_answers(job), history=history_text(load_resume()), problem=problem)


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect what you need to apply to one job yourself (started by tools.discord_bot).")
    parser.add_argument("app_id", type=int)
    parser.add_argument("--profile")
    parser.add_argument("--make", action="store_true", help="make the documents when there are none")
    args = parser.parse_args()
    select_profile(args.profile)
    try:
        result = collect(args.app_id, args.make)
    except Exception as e:
        run_log.log("ERROR", "what you need", error=type(e).__name__, message=str(e)[:300])
        result = dict(documents=[], answers=[], history="", problem=f"{type(e).__name__}: {' '.join(str(e).split())[:200]}")
    print("\n" + json.dumps(result), flush=True)   # plain ASCII, so no console can garble it


if __name__ == "__main__":
    main()
