"""The helper for the Firefox extension: fills the form you have open when you press its button. Ctrl-C stops it.

    python -m tools.autofill                     # answers with your default profile
    python -m tools.autofill --profile software

Only this window answers the extension: close it, and the extension can't fill anything. It never submits a form.
Setting it up: docs/firefox-extension.md
"""

import argparse
import sys

from autofill.find_job import find_job
from autofill.plan import make_plan
from autofill.server import Helper, KEY_FILE, PORT, load_key
from config.profile_loader import read_resume
from config.settings import RESUME_FILE
from db.profile_cli import add_profile_arguments, select_profile_from_args
from db.writes import init_db
from runtime import run_log
from views import ui


def answer(asked: dict) -> dict:
    """One press of the button: the page's links and fields in, what to fill out."""
    urls = [u for u in (asked.get("url"), asked.get("frame_url")) if isinstance(u, str)]
    job = find_job(urls)
    plan = make_plan(asked.get("fields"), job, read_resume(RESUME_FILE), add_job=asked.get("add_job"))   # read each time, so an edit counts at once
    if not asked.get("again"):   # one press asks again for questions that appear after an answer
        ui.tag("AUTOFILL", f"{job['title']} at {job['company']}" if job else "A job that isn't in your database")
    for f in plan["fill"]:
        ui.note(f"  {f['label'][:80]}: {f['shown']}  ({f['source']})")
    run_log.log("AUTOFILL", "form answered", job=job["job_url"] if job else None, fill=len(plan["fill"]), needs=len(plan["needs"]))
    return dict(plan, job=dict(title=job["title"], company=job["company"]) if job else None)


def main() -> None:
    parser = argparse.ArgumentParser(description="Answers the Firefox extension. Ctrl-C stops it.")
    add_profile_arguments(parser)
    args = parser.parse_args()
    profile = select_profile_from_args(args)
    init_db()
    key = load_key()
    try:
        helper = Helper(answer, profile, key)
    except OSError as e:
        sys.exit(f"[AUTOFILL] Couldn't listen on port {PORT}: {e}\n           Is the helper already running in another window?")
    ui.tag("AUTOFILL", f"Ready, with the profile '{profile}'. Open a job form in Firefox and press the extension's button. Ctrl-C stops this.")
    print(f"           Key for the extension (asked once): {key}\n           It is saved in {KEY_FILE}")   # print: the key stays out of the log
    try:
        helper.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        helper.server_close()
    ui.tag("AUTOFILL", "Stopped.")


if __name__ == "__main__":
    main()
