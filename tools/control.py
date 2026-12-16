"""Pause, resume or stop a running apply run, and see what is running.

    python -m tools.control pause      the run stops before its next job and waits
    python -m tools.control resume     carries on from the same place
    python -m tools.control stop       the run finishes the job it is on, then ends (exit code 3)
    python -m tools.control status     the control word, which runs are going, and the last log lines
    python -m tools.control unlock     delete lock files left behind by a run that is really gone (asks first)

You can also edit data\\control.txt by hand: one word, run | pause | stop.
"""

import argparse
from datetime import datetime
from pathlib import Path

import config.settings as _settings
from applying.run.loop_state import describe_states
from applying.submit import policy
from runtime import daily_limits
from console.prompts import confirm
from runtime import control_file, run_lock, run_log
from console.lines import decision, note, say, tag


def last_log_lines(count: int = 6) -> list[str]:
    path = Path(getattr(_settings, "LOG_DIR", _settings.PROJECT_DIR / "data" / "logs")) / f"{datetime.now():%Y-%m-%d}.log"
    try:
        return path.read_text(encoding="utf-8").splitlines()[-count:]
    except OSError:
        return []


def show_status() -> None:
    state = control_file.read()
    say("control", f"{state}   ({control_file.path()})", "yellow" if state != control_file.RUN else None)
    running = run_lock.holders()
    if not running:
        say("running", "nothing is running")
    for holder in running:
        say("running", run_lock.describe(holder))
    for line in describe_states():
        say("loop", line)
    for line in daily_limits.describe():
        say("today", line)
    say("submit", policy.describe())
    lines = last_log_lines()
    if lines:
        print()
        print("   last log lines:")
        for line in lines:
            print("   " + line[:160])   # printed plainly: reading the log must not add to it


def unlock() -> None:
    files = sorted(run_lock.lock_dir().glob("*.lock"))
    if not files:
        tag("LOCK", "No lock files.")
        return
    for path in files:
        info = run_lock.read_lock(path) or {}
        alive = bool(info) and run_lock.still_running(info)
        decision("warn" if alive else "skip", f"{path.name}: {run_lock.describe(info) if info else 'unreadable'}"
                 + (" - this run is STILL GOING (use  stop  first)" if alive else " - the run is gone"))
    if not confirm("Delete these lock files?"):
        return
    for path in files:
        try:
            path.unlink()
            run_log.log("LOCK", "removed by hand", file=str(path))
        except OSError as e:
            decision("bad", f"{path.name}: {e}")
    tag("LOCK", "Done.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Pause, resume or stop a running apply run.")
    parser.add_argument("command", choices=["pause", "resume", "stop", "status", "unlock"])
    args = parser.parse_args()
    run_log.log("CONTROL", f"command {args.command}")
    if args.command == "status":
        show_status()
    elif args.command == "unlock":
        unlock()
    else:
        state = control_file.write(args.command, "tools.control")
        meaning = {"pause": "a running run waits before its next job (the browser stays open).",
                   "run": "a paused run carries on from the same place.",
                   "stop": "a running run finishes the job it is on, then ends (exit code 3)."}[state]
        tag("CONTROL", f"{state}: {meaning}")
        if not run_lock.holders():
            note("(Nothing is running right now. The file is reset to run when the next run starts.)")


if __name__ == "__main__":
    main()