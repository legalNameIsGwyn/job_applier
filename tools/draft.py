"""Draft an answer to a question of an application form, from your resume and the job's posting.

    python -m tools.draft                       the job apply.py has open right now, in its other window
    python -m tools.draft --job LINK            the job behind a link (its posting, or the employer's page)
    python -m tools.draft "Why do you ...?"     the question on the command line, instead of pasting it

LINK can also be the job's number (the # column of tools.show_jobs) or part of the company or title. A job that isn't in your
database is only read, not saved. Nothing is typed into the form and nothing is saved: you copy the answer. Read it first.
"""

import argparse
import base64
import contextlib
import io
import subprocess
import sys

from add_job.identify_link import identify, normalize_input
from add_job.types import IntakeError
from applying.answers.draft import draft_answer
from applying.current_job import open_now
from autofill.find_job import find_job
from autofill.posting import read_posting
from config.apply_settings import FREE_TEXT_MAX_WORDS
from config.settings import USER_AGENT
from console.lines import tag
from db import tracking
from db.apply_queries import get_candidates
from db.profile_cli import add_profile_arguments, select_profile_from_args
from scoring.resume_loader import load_resume

UNPACK = "[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{}'))"
TRIES = 3   # the check for invented claims can reject a whole draft, and the next one is different


def saved_job(url: str) -> dict | None:
    return next(iter(get_candidates(0, 0, set, url=url)), None)


def _page(url: str) -> str:
    import requests
    reply = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
    reply.raise_for_status()
    return reply.text


def read_link(link: str) -> dict | None:
    """The posting behind a link that isn't in your database. None when the page can't be read as one."""
    tag("DRAFT", "This job isn't in your database. Reading its posting...")
    try:
        source, url = identify(link)
    except IntakeError:   # not LinkedIn, Indeed or freehire: the employer's own page
        try:
            posting, usable = read_posting({"html": _page(link)})
        except Exception as e:
            tag("DRAFT", f"Couldn't open that page ({type(e).__name__}).", "warn")
            return None
        return posting if usable else None
    try:
        return source.fetch(url).as_job()
    except IntakeError as e:
        tag("DRAFT", str(e), "warn")
        return None


def _choose(jobs: list[dict]) -> dict:
    """The one of these jobs you mean."""
    if len(jobs) == 1:
        return jobs[0]
    for n, job in enumerate(jobs, 1):
        print(f"   {n}. {job['title']} - {job['company']}")
    while True:
        answer = input("  Which one? ").strip()
        if answer.isdigit() and 0 < int(answer) <= len(jobs):
            return jobs[int(answer) - 1]


def named_job(ref: str) -> dict:
    """The job you named with --job."""
    if "://" not in ref and ("/" not in ref or " " in ref):   # a number or a name
        url, matches = tracking.resolve(ref)
        if not url and not matches:
            sys.exit(f"[DRAFT] No job matches '{ref}'. Use its link, its # from  python -m tools.show_jobs , or part of the company.")
        return _choose([j for j in (saved_job(u) for u in ([url] if url else [m["job_url"] for m in matches])) if j])
    try:
        link = normalize_input(ref)
    except IntakeError as e:
        sys.exit(f"[DRAFT] {e}")
    try:
        clean = identify(link)[1]
    except IntakeError:
        clean = link
    job = saved_job(clean) or find_job([clean]) or read_link(link)
    if job:
        return job
    tag("DRAFT", "Couldn't read the posting. Without it the answer is only about you and the job's title.", "warn")
    return dict(title=input("  Job title: ").strip(), company=input("  Company: ").strip(), description="")


def job_open_now(urls: list[str]) -> dict:
    jobs = [j for j in map(saved_job, urls) if j]
    if not jobs:
        sys.exit("[DRAFT] apply.py has no job open right now. Say which one:  python -m tools.draft --job LINK")
    return _choose(jobs[::-1])


def ask_question() -> str:
    print("  Paste the question, then press Enter on an empty line:")
    lines = []
    while True:
        try:
            line = input("  > ").strip()
        except EOFError:
            break
        if line:
            lines.append(line)
        elif lines:
            break
    return " ".join(lines)


def write(question: str, job: dict, words: int, note: str = "", before: str = "") -> str | None:
    """A draft, or None when there is no honest one. What went wrong is shown."""
    for _ in range(TRIES):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            text = draft_answer(question, load_resume(), job, note=note, before=before, max_words=words)
        if text:
            return text
        if "could not draft" in said.getvalue():   # the model is off: trying again doesn't help
            tag("DRAFT", " ".join(said.getvalue().split())[:300], "bad")
            return None
    tag("DRAFT", "No draft: nothing in it was backed by your resume. Add what is true with a note.", "warn")
    return None


def copy(text: str) -> None:
    try:
        packed = base64.b64encode(text.encode("utf-8")).decode()   # so no console can garble a character
        subprocess.run(["powershell", "-NoProfile", "-Command", f"Set-Clipboard -Value ({UNPACK.format(packed)})"], check=True, capture_output=True)
        tag("DRAFT", "Copied. Paste it into the form with Ctrl-V.", "ok")
    except Exception:
        tag("DRAFT", "Couldn't copy it: select it in the terminal instead.", "warn")


def talk(question: str, job: dict, words: int, note: str) -> None:
    """Show a draft, and write it again until you are happy with it."""
    text = write(question, job, words, note)
    while True:
        if text:
            print(f"\n{text}\n")
        reply = input("  c = copy it, n = another one, Enter = done, or type what it should say or change: ").strip()
        if not reply:
            return
        if reply.lower() == "c":
            if text:
                copy(text)
            continue
        if reply.lower() != "n":
            note = f"{note} {reply}".strip()
        text = write(question, job, words, note, before=text or "") or text


def main() -> None:
    parser = argparse.ArgumentParser(description="Draft an answer to a question of an application form.")
    add_profile_arguments(parser)
    parser.add_argument("question", nargs="?", help="the question (default: you paste it)")
    parser.add_argument("--job", metavar="LINK", help="the job's link, number or company (default: the job apply.py has open now)")
    parser.add_argument("--note", default="", help="what the answer should mention; what it says about you counts as true")
    parser.add_argument("--words", type=int, default=FREE_TEXT_MAX_WORDS, help=f"the most words (default: {FREE_TEXT_MAX_WORDS})")
    args = parser.parse_args()
    urls = []
    if not args.job:
        urls, profile = open_now()
        if profile and not args.profile:   # that run's resume, not the default one
            sys.exit(subprocess.call([sys.executable, "-m", "tools.draft", *sys.argv[1:], "--profile", profile]))
    select_profile_from_args(args)
    try:
        job = named_job(args.job) if args.job else job_open_now(urls)
        tag("DRAFT", f"{job['title']} at {job['company']}")
        question = args.question or ask_question()
        if not question:
            return
        if sys.stdin.isatty():
            talk(question, job, args.words, args.note)
        else:
            text = write(question, job, args.words, args.note)
            print(text or "")
    except (KeyboardInterrupt, EOFError):
        print()


if __name__ == "__main__":
    main()
