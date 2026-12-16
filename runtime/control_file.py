"""Pause, resume or stop a run from outside: a control file that holds one word.

    data/control.txt      run  |  pause  |  stop        (a missing or empty file means run)

Change it with  python -m tools.control pause | resume | stop,  or edit the file by hand.

    pause   the run stops before its next job and waits (the browser stays open, nothing is lost)
    resume  carries on from the same place
    stop    the run finishes the job it is on, then ends (exit code 3)

A run resets the file to "run" when it starts, so an old word never stops a new run. checkpoint() is called
between jobs; a small watcher thread also turns "stop" into runtime.stop_flag's stop flag, so a run that is waiting
for your answer to a question ends too. Never raises: a control problem must not break a run.
"""

import os
import threading
from pathlib import Path

import config.apply_settings as _cfg
from runtime import run_log
from runtime.stop_flag import request_stop, stop_requested, wait
from views import ui

RUN, PAUSE, STOP = "run", "pause", "stop"
WORDS = {"run": RUN, "resume": RUN, "start": RUN, "pause": PAUSE, "stop": STOP}
POLL_SECONDS = 2.0

_watcher: threading.Thread | None = None


def path() -> Path:
    return Path(getattr(_cfg, "CONTROL_FILE", _cfg.PROJECT_DIR / "data" / "control.txt"))


def read() -> str:
    """run, pause or stop. A missing, empty or unknown file means run."""
    try:
        word = path().read_text(encoding="utf-8").strip().lower()
    except OSError:
        return RUN
    return WORDS.get(word, RUN)


def write(word: str, who: str = "") -> str:
    """Set the control word (run, resume, pause or stop). Returns the word stored."""
    state = WORDS[word.strip().lower()]
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    tmp.write_text(state + "\n", encoding="utf-8")
    os.replace(tmp, target)
    run_log.log("CONTROL", "set", word=state, by=who or None)
    return state


def reset() -> None:
    """Start of a run: forget an old pause or stop."""
    try:
        if path().exists():
            was = read()
            write(RUN, "run start")
            if was != RUN:
                run_log.log("CONTROL", "reset at start", was=was)
    except Exception:
        pass


def checkpoint(where: str = "") -> bool:
    """Call between jobs. True = carry on. False = stop now. While the file says pause, waits here."""
    try:
        if stop_requested():
            return False
        state = read()
        if state == STOP:
            _stop(where)
            return False
        if state == PAUSE:
            ui.tag("CONTROL", f"paused {where}".strip() + ". Run  python -m tools.control resume  to carry on, or  stop  to end the run.", "warn")
            while True:
                if wait(POLL_SECONDS):
                    return False                   # Ctrl-C, or the watcher saw "stop"
                state = read()
                if state == STOP:
                    _stop(where)
                    return False
                if state == RUN:
                    ui.tag("CONTROL", "resumed")
                    return True
        return True
    except Exception as e:
        run_log.log("ERROR", "control checkpoint", message=str(e))
        return not stop_requested()


def _stop(where: str) -> None:
    ui.tag("CONTROL", f"stop requested {where}".strip() + ": finishing, then ending the run.", "warn")
    request_stop()


def start_watcher() -> None:
    """A background thread that sets runtime.stop_flag's flag as soon as the file says stop (checked every 2 seconds)."""
    global _watcher
    if _watcher is not None and _watcher.is_alive():
        return

    def watch() -> None:
        while not stop_requested():
            try:
                if read() == STOP:
                    _stop("(seen by the watcher)")
                    return
            except Exception:
                pass
            wait(POLL_SECONDS)

    _watcher = threading.Thread(target=watch, name="control-watcher", daemon=True)
    _watcher.start()