"""Prepares your Indeed jobs for you to apply to yourself: the resume, the cover letter and answers to the usual questions.

The Discord bot starts it in a terminal window when you type /indeed:  python -m remote.indeed_jobs --profile NAME --session ID
It never opens Indeed. It makes the documents of the best job, then of the one after it while you work on the first, and so on.
It and the bot (remote/indeed_desk.py) talk through two files in data/remote/indeed/:

    state.json    written here: {"session", "pid", "process_started", "state": "working" | "done", "left", "ready": [a card per job]}
    taken.json    written by the bot: {"session", "done": [ids you are through with], "stop": true}

What you did with a job is saved by the bot itself, so it counts even when this program has ended.
"""

import argparse
import os
import time
from pathlib import Path

from applying.answers.engine import Answerer
from applying.links.ats_detect import detect_ats
from applying.links.link_markers import NO_LINK_MARKERS
from config.settings import COVER_LETTER_FILENAME, MIN_SCORE, RESUME_FILENAME
from db.active_profile import active_profile_name, select_profile
from db.apply_queries import get_candidates
from db.by_hand import job_ids
from db.writes import init_db
from documents.create import create_application
from documents.naming import job_folder, name_fields, render_name
from remote import settings
from runtime import run_lock, run_log
from runtime.exit_codes import EXIT_OK, EXIT_STOPPED, finish
from runtime.process_info import process_start
from scoring.resume_loader import load_resume
from sheet.auto_sync import auto_sync
from sheet.job_rows import add_job_row, handled_urls
from views import ui

FOLDER = settings.DATA / "remote" / "indeed"
AHEAD = 2             # how many jobs are ready at once: the one you are on, and the next
LOOK_SECONDS = 1
YES_NO = ["Yes", "No"]

# What Indeed and employers ask most. Only your rules (config/answers.py) and saved answers are used; the model writes nothing
# here, and a question without an answer isn't listed.  (question, kind, choices)
USUAL = [
    ("Phone number", "text", []),
    ("Street address", "text", []),
    ("City", "text", []),
    ("Zip code", "text", []),
    ("Desired pay", "text", []),
    ("When can you start?", "text", []),
    ("Are you legally authorized to work in the United States?", "radio", YES_NO),
    ("Will you now or in the future require sponsorship for an employment visa?", "radio", YES_NO),
    ("Are you at least 18 years old?", "radio", YES_NO),
    ("Are you willing to work onsite 5 days a week?", "radio", YES_NO),
    ("Have you ever worked for this company before?", "radio", YES_NO),
    ("Highest level of education", "text", []),
    ("Most recent job title", "text", []),
    ("Most recent employer", "text", []),
    ("LinkedIn profile", "text", []),
]


def by_hand_only(job: dict) -> bool:
    """An Indeed job without an employer's link: only Indeed's own form is left."""
    link = job.get("apply_url")
    return detect_ats(job["job_url"]) == "indeed" and (not link or link in NO_LINK_MARKERS or detect_ats(link) == "indeed")


def find_jobs(min_score: float, days: float) -> list[dict]:
    from applying.run_pass import drop_filtered   # here: it brings the form fillers along
    jobs = drop_filtered([j for j in get_candidates(min_score, days, handled_urls) if by_hand_only(j)])
    ids = job_ids([j["job_url"] for j in jobs])
    return [{**j, "id": ids[j["job_url"]]} for j in jobs if j["job_url"] in ids]


def usual_answers(job: dict, answerer=None) -> list[list[str]]:
    """[question, answer] for the usual questions that a rule or a saved answer covers."""
    answerer = answerer or Answerer(load_resume(), job, ask_unknown=False, draft_free_text=False)
    found = []
    for label, kind, options in USUAL:
        value, _source = answerer.answer({"label": label, "kind": kind, "options": options, "required": True})
        if value:
            found.append([label, value])
    return found


def make_documents(job: dict) -> tuple[list[str], str]:
    """(resume and cover letter paths, what went wrong or ""). Documents that are already there are used as they are."""
    folder, problem = job_folder(job), ""
    try:
        create_application(job)
        if not run_lock.holders():   # a run writes the sheet too. Without a row now, find.py adds it later
            add_job_row(job, folder.name)
    except Exception as e:
        problem = f"{type(e).__name__}: {' '.join(str(e).split())[:200]}"
        run_log.log("ERROR", "documents for indeed", job=job["job_url"], error=type(e).__name__, message=str(e)[:300])
        ui.tag("INDEED", f"No documents for this one: {problem}", "warn")
    fields = name_fields(load_resume(), job)
    files = [folder / f"{render_name(name, fields)}.docx" for name in (RESUME_FILENAME, COVER_LETTER_FILENAME)]
    return [str(f) for f in files if f.exists()], problem


def prepare(job: dict) -> dict:
    """Everything the bot shows you about one job."""
    ui.job_head(job["title"], job["company"], job["job_url"])
    files, problem = make_documents(job)
    try:
        answers = usual_answers(job)
    except Exception as e:   # a mistake in config/answers.py shouldn't hide the job
        answers, problem = [], problem or f"{type(e).__name__}: {str(e)[:200]}"
    return dict(id=job["id"], profile=active_profile_name(), title=job["title"], company=job["company"], location=job.get("location") or "",
                salary=job.get("salary") or "", score=job["match_score"], link=job["job_url"], folder=job_folder(job).name,
                documents=files, answers=answers, problem=problem)


def work(session: str, jobs: list[dict], folder: Path = FOLDER, make=prepare, sync=None) -> bool:
    """Keep AHEAD jobs ready until there are none left. True = all of them are done, False = you stopped it."""
    pid = os.getpid()
    state = dict(session=session, pid=pid, process_started=process_start(pid), state="working", left=len(jobs), ready=[])
    settings.write("state.json", state, folder)
    queue, saved = list(jobs), 0
    while True:
        taken = settings.read("taken.json", folder)
        taken = taken if taken.get("session") == session else {}
        done = set(taken.get("done") or [])
        if taken.get("stop"):
            return False
        if len(done) != saved and sync:
            sync()   # what you did with it goes into the sheet
        saved = len(done)
        open_now = [card for card in state["ready"] if card["id"] not in done]
        if queue and len(open_now) < AHEAD:
            state["ready"].append(make(queue.pop(0)))
            state["left"] = len(queue)
            settings.write("state.json", state, folder)
            ui.tag("INDEED", "Ready. You see it in Discord." if not open_now else "Ready for when you are done with the one before it.")
            continue
        if not queue and not open_now:
            return True
        time.sleep(LOOK_SECONDS)


def sync_sheet() -> None:
    """Unless a run is going: both would write the same file, and the run syncs when it ends."""
    if not run_lock.holders():
        auto_sync()


def end(session: str, result: str, detail: str = "", folder: Path = FOLDER) -> None:
    state = settings.read("state.json", folder)
    state = state if state.get("session") == session else dict(session=session, ready=[], left=0)
    settings.write("state.json", {**state, "state": "done", "result": result, "detail": detail}, folder)


def main() -> None:
    from config.settings import STALE_AFTER_DAYS
    parser = argparse.ArgumentParser(description="Prepare Indeed jobs to apply to by hand (started by the Discord bot's /indeed).")
    parser.add_argument("--session", required=True)
    parser.add_argument("--profile")
    parser.add_argument("--top", type=int, default=10, help="most jobs to prepare")
    args = parser.parse_args()
    select_profile(args.profile)
    run_log.start("indeed helper", profile=active_profile_name())
    result, detail = "error", "it stopped early"
    try:
        init_db()
        sync_sheet()   # a status you typed in the sheet counts before jobs are chosen
        jobs = find_jobs(MIN_SCORE, STALE_AFTER_DAYS)
        ui.tag("INDEED", f"{len(jobs)} Indeed job(s) without an employer's link. You apply to them yourself, from Discord."
               + (f" Doing the best {args.top}." if len(jobs) > args.top else ""))
        run_log.log("INDEED", "jobs", found=len(jobs), top=args.top)
        finished = work(args.session, jobs[:args.top], sync=sync_sheet)
        result, detail = "finished" if finished else "stopped", "" if jobs else "none"
    except KeyboardInterrupt:
        result, detail = "stopped", ""
        ui.tag("INDEED", "Stopped.", "warn")
    except ModuleNotFoundError as e:   # without the sheet it would offer jobs you already dealt with
        detail = f"{e.name} isn't installed for the Python that runs the bot. On the computer: python -m pip install {e.name}"
        raise
    except Exception as e:
        detail = f"{type(e).__name__}: {' '.join(str(e).split())[:200]}"
        raise
    finally:
        end(args.session, result, detail)
    sync_sheet()
    finish(EXIT_OK if result == "finished" else EXIT_STOPPED)


if __name__ == "__main__":
    main()
