"""What a scheduler or a watchdog sees when a run ends.

    0  finished, or there was nothing to do
    1  error (the program crashed or refused to start)
    2  another run holds the lock (runtime/run_lock.py)
    3  stopped by you (Ctrl-C, or the control file)
"""

from runtime import run_log

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_LOCKED = 2
EXIT_STOPPED = 3
EXIT_NAMES = {EXIT_OK: "ok", EXIT_ERROR: "error", EXIT_LOCKED: "locked", EXIT_STOPPED: "stopped"}


def log_end(code: int) -> None:
    """The last line of a run in the log."""
    run_log.log("RUN", "end", exit_code=code, meaning=EXIT_NAMES.get(code, "?"))


def finish(code: int) -> None:
    """Log the end of the run and exit with `code`."""
    log_end(code)
    raise SystemExit(code)
