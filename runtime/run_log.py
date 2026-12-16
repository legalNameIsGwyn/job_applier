"""The run log: one line for every action, easy for people and for programs to read.

    [2026-11-30 15:38:02]: PARKED/sign-in needed | job="https://..." | company="Acme"

    header   what kind of event (RUN, STEP, JOB, RESULT, NOTE, DB, FILL, ERROR, or a [TAG] such as APPLY)
    action   what happened (free text; the header never contains a "/", so split on the first one)
    fields   "key=value" pairs after each " | ". Text values are in double quotes (JSON style); numbers
             and true/false are not. A field with no value is left out.

Everything printed through console/lines.py (tag, decision, say, note, step, job_head) is written here
too, so the log follows the screen. Code that does something without printing calls log() itself.
One file per day: LOG_DIR/YYYY-MM-DD.log. Never raises: a logging problem must not stop a run.
"""

import json
import os
import re
import sys
import threading
import traceback
from datetime import datetime, timedelta
from pathlib import Path

import config.settings as _settings

_LOCK = threading.Lock()
_ANSI = re.compile(r"\033\[[0-9;]*m")


def _folder() -> Path:
    folder = Path(getattr(_settings, "LOG_DIR", _settings.PROJECT_DIR / "data" / "logs"))
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _text(value) -> str:
    """One line, no color codes, no "|": how free text goes into the log."""
    return " ".join(_ANSI.sub("", str(value)).replace("|", "/").split())


def _value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(_text(value), ensure_ascii=False)


def log(header: str, action: str = "", **fields) -> None:
    """Write one line:  [time]: HEADER/action | key=value | ..."""
    if not getattr(_settings, "LOG_ENABLED", True):
        return
    try:
        head = _text(header).upper().replace("/", "-") or "LOG"
        line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}]: {head}" + (f"/{_text(action)}" if action else "")
        for key, value in fields.items():
            if value is not None:
                line += f" | {key}={_value(value)}"
        with _LOCK, open(_folder() / f"{datetime.now():%Y-%m-%d}.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _delete_old() -> None:
    try:
        cutoff = datetime.now() - timedelta(days=int(getattr(_settings, "LOG_KEEP_DAYS", 30)))
        for path in _folder().glob("????-??-??.log"):
            try:
                if datetime.strptime(path.stem, "%Y-%m-%d") < cutoff:
                    path.unlink()
            except Exception:
                pass
    except Exception:
        pass


def log_crashes() -> None:
    """Also write a crash that nothing else catches to the log (Python still prints it)."""
    previous = sys.excepthook

    def hook(kind, error, trace):
        if issubclass(kind, KeyboardInterrupt):
            log("RUN", "interrupted")
        else:
            log("ERROR", "crash", type=kind.__name__, message=str(error),
                trace="".join(traceback.format_tb(trace))[-1500:])
        previous(kind, error, trace)

    sys.excepthook = hook


def start(mode: str, **fields) -> None:
    """First line of a run. Also deletes logs older than LOG_KEEP_DAYS and logs a crash nothing else catches."""
    log("RUN", "start", mode=mode, pid=os.getpid(), argv=" ".join(sys.argv[1:]), **fields)
    _delete_old()
    log_crashes()
