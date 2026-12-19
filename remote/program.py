"""Starting, stopping and looking at  apply.py --full-auto  for the Discord bot. The rules of a run stay in its own settings."""

import os
import subprocess
import sys

from applying.run.loop_state import describe_states
from applying.submit import policy
from config.settings import PROJECT_DIR
from runtime import control_file, daily_limits, run_lock, run_log

FILLING = "remote send"   # the lock of remote/send_one.py: the bot's own work, not a run


def profiles() -> list[str]:
    return sorted(p.parent.name for p in (PROJECT_DIR / "profiles").glob("*/profile.py") if not p.parent.name.startswith("_"))


def runs() -> list[dict]:
    """The runs going now, without the form the bot itself is filling."""
    return [h for h in run_lock.holders() if not str(h.get("command", "")).startswith(FILLING)]


def arguments(profile: str, jobs: int | None, scrape: bool) -> list[str]:
    return ["apply.py", "--full-auto", "--profile", profile, *(["--top", str(jobs)] if jobs else []), *([] if scrape else ["--cycles", "0"])]


def start(profile: str, jobs: int | None, scrape: bool) -> subprocess.Popen:
    """Start a run in a window of its own, so it goes on when the bot stops."""
    if profile not in profiles():
        raise ValueError(f"there is no profile called {profile}")
    command = arguments(profile, jobs, scrape)
    run_log.log("DISCORD", "start run", command=" ".join(command))
    return subprocess.Popen([sys.executable, *command], cwd=str(PROJECT_DIR), creationflags=subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0)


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
