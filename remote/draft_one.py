"""Drafts an answer to one question of a parked job, for the Discord bot. Nothing is saved and no form is opened.

The bot starts it when you tap "Draft it for me":  python -m remote.draft_one APPLICATION_ID --profile NAME
It is a program of its own because the resume and the model belong to the job's profile. It reads {"question", "long", "note",
"before"} from its input and prints one last line of JSON: {"text", "why"}. text None = no honest answer, and why says it.
"""

import argparse
import contextlib
import io
import json
import sys

from applying.answers.draft import draft_answer
from config.apply_settings import FREE_TEXT_MAX_WORDS
from db.active_profile import select_profile
from db.apply_queries import parked_jobs
from db.remote import parked
from runtime import run_log
from scoring.resume_loader import load_resume

ONE_LINE_WORDS = 30   # for a box of one line
TRIES = 3


def _reason(said: str) -> str:
    if "self-check removed" in said or not said.strip():
        return "nothing in it was backed by your resume or your note"
    return " ".join(said.split())[:300]


def draft(app_id: int, ask: dict) -> dict:
    found = next(iter(parked(app_id)), None)
    job = next(iter(parked_jobs(found["job_url"])), None) if found else None
    if job is None:
        return dict(text=None, why="the job isn't on the parked list any more")
    for _ in range(TRIES):   # the self-check can reject a whole draft, and the next one is different
        said = io.StringIO()
        with contextlib.redirect_stdout(said):   # what it would print in a terminal says why there is no draft
            text = draft_answer(ask["question"], load_resume(), job, note=ask.get("note") or "", before=ask.get("before") or "",
                                max_words=FREE_TEXT_MAX_WORDS if ask.get("long") else ONE_LINE_WORDS)
        if text or "could not draft" in said.getvalue():   # the model is off: trying again doesn't help
            break
    return dict(text=text, why="" if text else _reason(said.getvalue()))


def main() -> None:
    parser = argparse.ArgumentParser(description="Draft one answer (started by tools.discord_bot).")
    parser.add_argument("app_id", type=int)
    parser.add_argument("--profile")
    args = parser.parse_args()
    select_profile(args.profile)
    ask = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    try:
        result = draft(args.app_id, ask)
    except Exception as e:
        run_log.log("ERROR", "draft for discord", error=type(e).__name__, message=str(e)[:300])
        result = dict(text=None, why=f"{type(e).__name__}: {' '.join(str(e).split())[:200]}")
    print("\n" + json.dumps(result), flush=True)   # plain ASCII, so no console can garble it


if __name__ == "__main__":
    main()
