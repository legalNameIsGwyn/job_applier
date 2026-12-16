"""KEEP"""

import atexit
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import config.apply_settings as _cfg
from runtime import run_log
from runtime.exit_codes import EXIT_LOCKED
from runtime.process_info import is_alive, process_start

FULL_AUTO, ATTENDED = "full-auto", "attended"
_SAME_START_SECONDS = 5    # recorded and current process start times may differ by this much
_mine: Path | None = None


class Held(Exception):
    """Another run is going. `holders` lists the runs in the way."""

    def __init__(self, holders: list[dict]):
        self.holders = holders
        super().__init__("; ".join(describe(h) for h in holders))


def lock_dir() -> Path:
    folder = Path(getattr(_cfg, "LOCK_DIR", _cfg.PROJECT_DIR / "data" / "locks"))
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def describe(holder: dict) -> str:
    """full-auto run (process 1234, started 2026-12-01 14:50:03): apply.py --full-auto"""
    return f"{holder.get('mode', '?')} run (process {holder.get('pid', '?')}, started {holder.get('started', '?')})" \
           + (f": {holder['command']}" if holder.get("command") else "")


def still_running(info: dict) -> bool:
    """Is the run this lock file describes still going? (the same process, not just the same id)"""
    pid = int(info.get("pid") or 0)
    if not pid or not is_alive(pid):
        return False
    recorded, now = info.get("process_started"), process_start(pid)
    if recorded and now and abs(float(recorded) - now) > _SAME_START_SECONDS:
        return False     # a different program got this process id after the run ended
    return True


def read_lock(path: Path) -> dict | None:
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
        return info if isinstance(info, dict) else None
    except (OSError, ValueError):
        return None


def holders() -> list[dict]:
    """The runs going right now. Lock files of runs that are gone are deleted here."""
    found = []
    for path in sorted(lock_dir().glob("*.lock")):
        info = read_lock(path)
        if info is None:
            try:
                fresh = time.time() - path.stat().st_mtime < 5      # being written this moment
            except OSError:
                continue
            if fresh:
                found.append({"mode": "?", "pid": 0, "file": str(path)})
                continue
        elif still_running(info):
            found.append({**info, "file": str(path)})
            continue
        try:
            path.unlink()
            run_log.log("LOCK", "stale removed", file=str(path), pid=(info or {}).get("pid"))
        except OSError:
            pass
    return found


def acquire(mode: str, command: str = "") -> None:
    """Take the lock for this run, or raise Held. It is given back when the program ends."""
    global _mine
    live = holders()
    blocking = live if mode == FULL_AUTO else [h for h in live if h.get("mode") == FULL_AUTO]
    if blocking:
        raise Held(blocking)
    pid = os.getpid()
    path = lock_dir() / ("full-auto.lock" if mode == FULL_AUTO else f"attended-{pid}.lock")
    info = {"mode": mode, "pid": pid, "process_started": process_start(pid),
            "started": f"{datetime.now():%Y-%m-%d %H:%M:%S}", "command": command or " ".join(sys.argv)}
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)   # fails if another full-auto run got there first
    except FileExistsError:
        raise Held(holders() or [{"mode": mode, "file": str(path)}]) from None
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(info, f)
    _mine = path
    atexit.register(release)
    run_log.log("LOCK", "acquired", mode=mode, file=str(path))


def release() -> None:
    """Give the lock back (also done automatically when the program ends)."""
    global _mine
    if _mine is None:
        return
    try:
        _mine.unlink()
    except OSError:
        pass
    run_log.log("LOCK", "released", file=str(_mine))
    _mine = None


def acquire_or_exit(mode: str, command: str = "") -> None:
    """acquire(), or print why and end the program with exit code 2."""
    try:
        acquire(mode, command)
    except Held as held:
        from console.lines import tag
        tag("LOCK", f"Not starting: {held}", "bad")
        tag("LOCK", "Another run is going. If it is really gone:  python -m tools.control status  and  unlock")
        run_log.log("RUN", "refused", reason=str(held))
        run_log.log("RUN", "end", exit_code=EXIT_LOCKED, meaning="locked")
        raise SystemExit(EXIT_LOCKED)
