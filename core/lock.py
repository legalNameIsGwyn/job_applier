"""One run at a time where it matters: lock files, so runs don't fight over the database and the browser profile.

    --full-auto run   needs the machine to itself: it won't start while ANY other run is going,
                      and while it runs nothing else starts
    any other run     (apply_jobs.py, main.py) only refuses to start while a --full-auto run is going,
                      so using the tools yourself works exactly as before

Each running program writes a small file in LOCK_DIR (data/locks/): full-auto.lock or attended-<pid>.lock, with its
process id, when that process started, and its command line. A file whose process is gone (a crash, a power cut,
a reboot) is stale and is deleted by the next run. The start time also tells a crashed run from an unrelated
program that was later given the same process id. Not tested on Windows by the author: if a lock ever sticks,
`python -m tools.control status` shows it and `python -m tools.control unlock` removes it.
"""

import atexit
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import config.apply_settings as _cfg
from core import runlog

FULL_AUTO, ATTENDED = "full-auto", "attended"
EXIT_LOCKED = 2            # the same number as applying/auto_mode.py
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
    """full-auto run (process 1234, started 2026-12-01 14:50:03): apply_jobs.py --full-auto"""
    return f"{holder.get('mode', '?')} run (process {holder.get('pid', '?')}, started {holder.get('started', '?')})" \
           + (f": {holder['command']}" if holder.get("command") else "")


# ---------------------------------------------------------------------------------- processes

def _windows_kernel():
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    return kernel


def is_alive(pid: int) -> bool:
    """Is a process with this id running right now?"""
    if pid == os.getpid():
        return True
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            kernel = _windows_kernel()
            handle = kernel.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return ctypes.get_last_error() == 5           # access denied: it exists, it is just not ours
            try:
                code = wintypes.DWORD()
                return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
            finally:
                kernel.CloseHandle(handle)
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return True      # can't tell: assume it is running (a run refusing to start is safer than two runs)


def process_start(pid: int) -> float | None:
    """When this process started (seconds since 1970), or None when that can't be found out."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            kernel = _windows_kernel()
            handle = kernel.OpenProcess(0x1000, False, pid)
            if not handle:
                return None
            try:
                times = [wintypes.FILETIME() for _ in range(4)]   # created, exited, kernel, user
                if not kernel.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                    return None
                ticks = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime   # 100 ns since 1601
                return ticks / 10_000_000 - 11_644_473_600
            finally:
                kernel.CloseHandle(handle)
        stat = Path(f"/proc/{pid}/stat").read_text()
        started_ticks = int(stat.rsplit(")", 1)[1].split()[19])
        boot = next(float(line.split()[1]) for line in Path("/proc/stat").read_text().splitlines() if line.startswith("btime"))
        return boot + started_ticks / os.sysconf("SC_CLK_TCK")
    except Exception:
        return None


def _still_running(info: dict) -> bool:
    """Is the run this lock file describes still going? (the same process, not just the same id)"""
    pid = int(info.get("pid") or 0)
    if not pid or not is_alive(pid):
        return False
    recorded, now = info.get("process_started"), process_start(pid)
    if recorded and now and abs(float(recorded) - now) > _SAME_START_SECONDS:
        return False     # a different program got this process id after the run ended
    return True


# --------------------------------------------------------------------------------- the locks

def _read(path: Path) -> dict | None:
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
        return info if isinstance(info, dict) else None
    except (OSError, ValueError):
        return None


def holders() -> list[dict]:
    """The runs going right now. Lock files of runs that are gone are deleted here."""
    found = []
    for path in sorted(lock_dir().glob("*.lock")):
        info = _read(path)
        if info is None:
            try:
                fresh = time.time() - path.stat().st_mtime < 5      # being written this moment
            except OSError:
                continue
            if fresh:
                found.append({"mode": "?", "pid": 0, "file": str(path)})
                continue
        elif _still_running(info):
            found.append({**info, "file": str(path)})
            continue
        try:
            path.unlink()
            runlog.log("LOCK", "stale removed", file=str(path), pid=(info or {}).get("pid"))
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
    runlog.log("LOCK", "acquired", mode=mode, file=str(path))


def release() -> None:
    """Give the lock back (also done automatically when the program ends)."""
    global _mine
    if _mine is None:
        return
    try:
        _mine.unlink()
    except OSError:
        pass
    runlog.log("LOCK", "released", file=str(_mine))
    _mine = None


def acquire_or_exit(mode: str, command: str = "") -> None:
    """acquire(), or print why and end the program with exit code 2."""
    try:
        acquire(mode, command)
    except Held as held:
        from core.console import tag
        tag("LOCK", f"Not starting: {held}", "bad")
        tag("LOCK", "Another run is going. If it is really gone:  python -m tools.control status  and  unlock")
        runlog.log("RUN", "refused", reason=str(held))
        runlog.log("RUN", "end", exit_code=EXIT_LOCKED, meaning="locked")
        raise SystemExit(EXIT_LOCKED)