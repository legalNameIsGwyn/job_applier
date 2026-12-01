"""Unattended mode (apply_jobs.py --full-auto) and the exit codes.

set_full_auto(True) is called once at the start of a run. After that nothing in the run may ask you
anything: blockers park the job (applying/blocked.py), and the "park these now?" question is skipped.
Everything else asks full_auto() when it needs to know.

Exit codes (what a scheduler or a watchdog sees):
    0  finished, or there was nothing to do
    1  error (the program crashed or refused to start)
    2  another run holds the lock (used by the lock file, added later)
    3  stopped by you (Ctrl-C, or the control file)
"""

from applying.blocked import set_parking
from core import runlog

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_LOCKED = 2
EXIT_STOPPED = 3
EXIT_NAMES = {EXIT_OK: "ok", EXIT_ERROR: "error", EXIT_LOCKED: "locked", EXIT_STOPPED: "stopped"}

_on = False


def set_full_auto(on: bool) -> None:
    """Switch unattended mode on for this run. It also turns parking on, so nothing asks you."""
    global _on
    _on = bool(on)
    if _on:
        set_parking(True)
    runlog.log("RUN", "full-auto on" if _on else "full-auto off")


def full_auto() -> bool:
    return _on


def log_end(code: int) -> None:
    """The last line of a run in the log."""
    runlog.log("RUN", "end", exit_code=code, meaning=EXIT_NAMES.get(code, "?"))


def finish(code: int) -> None:
    """Log the end of the run and exit with `code`."""
    log_end(code)
    raise SystemExit(code)