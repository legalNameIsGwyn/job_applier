"""Starting, stopping and looking at  apply.py --full-auto  for the Discord bot. The rules of a run stay in its own settings."""

import asyncio
import json
import subprocess
import sys

from applying.run.loop_state import describe_states
from applying.submit import policy
from config.settings import PROJECT_DIR
from remote.window import open_window, Window
from runtime import control_file, daily_limits, run_lock, run_log

COLLECT_SECONDS, MAKE_SECONDS = 90, 1200   # remote/what_you_need.py, without and with making documents
DRAFT_SECONDS = 300       # a draft that isn't there by then won't come
FILLING = "remote send"   # the lock of remote/send_one.py: the bot's own work, not a run


def profiles() -> list[str]:
    return sorted(p.parent.name for p in (PROJECT_DIR / "profiles").glob("*/profile.py") if not p.parent.name.startswith("_"))


def runs() -> list[dict]:
    """The runs going now, without the form the bot itself is filling."""
    return [h for h in run_lock.holders() if not str(h.get("command", "")).startswith(FILLING)]


def arguments(profile: str, jobs: int | None, scrape: bool) -> list[str]:
    return ["apply.py", "--full-auto", "--profile", profile, *(["--top", str(jobs)] if jobs else []), *([] if scrape else ["--cycles", "0"])]


def start(profile: str, jobs: int | None, scrape: bool) -> Window:
    """Start a run in a terminal window of its own, where you see everything it prints."""
    if profile not in profiles():
        raise ValueError(f"there is no profile called {profile}")
    command = arguments(profile, jobs, scrape)
    run_log.log("DISCORD", "start run", command=" ".join(command))
    return open_window(f"Hanapply run - {profile}", command)


def fill(job: dict) -> Window:
    """Start remote/send_one.py for one parked job, in a terminal window of its own."""
    return open_window(f"Hanapply form - {job['title']} - {job['company']}"[:150], ["-m", "remote.send_one", str(job["id"]), "--profile", job["profile"]])


def indeed(profile: str, jobs: int, session: str) -> Window:
    """Start remote/indeed_jobs.py, which prepares Indeed jobs for you to apply to, in a terminal window of its own."""
    if profile not in profiles():
        raise ValueError(f"there is no profile called {profile}")
    return open_window(f"Hanapply Indeed jobs - {profile}", ["-m", "remote.indeed_jobs", "--profile", profile, "--session", session, "--top", str(jobs)])


async def what_you_need(job: dict, make: bool = False) -> dict:
    """The documents and answers for a job you apply to yourself (remote/what_you_need.py), collected out of sight. Never raises."""
    child = None
    try:
        child = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "remote.what_you_need", str(job["id"]), "--profile", job["profile"], *(["--make"] if make else []), cwd=str(PROJECT_DIR),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out, _ = await asyncio.wait_for(child.communicate(), MAKE_SECONDS if make else COLLECT_SECONDS)
        return json.loads(out.decode("ascii", "replace").strip().splitlines()[-1])
    except Exception as e:
        run_log.log("ERROR", "what you need", application=job["id"], error=type(e).__name__, message=str(e)[:300])
        return dict(documents=[], answers=[], history="", problem="they could not be collected, see the log")
    finally:
        if child and child.returncode is None:
            child.kill()


async def draft(job: dict, ask: dict) -> dict:
    """Let the model draft an answer (remote/draft_one.py), out of sight. {"text", "why"}; text None = there is none."""
    child = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "remote.draft_one", str(job["id"]), "--profile", job["profile"], cwd=str(PROJECT_DIR),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        out, _ = await asyncio.wait_for(child.communicate(json.dumps(ask).encode("utf-8")), DRAFT_SECONDS)
        return json.loads(out.decode("ascii", "replace").strip().splitlines()[-1])
    except TimeoutError:
        return dict(text=None, why="the model took too long")
    except (ValueError, IndexError):
        return dict(text=None, why="the program that drafts stopped. Today's log in data/logs says more")
    finally:
        if child.returncode is None:
            child.kill()


def stop() -> bool:
    """Ask the run to end after the job it is on. False = nothing is running."""
    if not runs():
        return False
    control_file.write(control_file.STOP, "discord")
    return True


def status() -> list[str]:
    going = [run_lock.describe(h) for h in run_lock.holders()]
    word = control_file.read()
    return [*(going or ["Nothing is running."]), *([f"Asked to: {word}"] if going and word != control_file.RUN else []),
            *describe_states(), *daily_limits.describe(), policy.describe()]
