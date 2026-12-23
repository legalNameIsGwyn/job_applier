"""Which job a run has open right now, for a command in another window (tools/draft.py).

It is read from the run log: a job that a run still going has started and not finished.
"""

import json
import re
from datetime import datetime, timedelta

from runtime import run_log, run_lock

_LINE = re.compile(r'^\[(.{19})\]: APPLY/job (start|finished) \| job=("(?:[^"\\]|\\.)*")')


def still_open(lines, since: str) -> list[str]:
    """The jobs (job_url) started at or after `since` and not finished, the latest last."""
    going = []
    for line in lines:
        m = _LINE.match(line)
        if not m or m[1] < since:
            continue
        job = json.loads(m[3])
        if job in going:
            going.remove(job)
        if m[2] == "start":
            going.append(job)
    return going


def open_now() -> tuple[list[str], str | None]:
    """(the jobs open now, the profile that run was started with). The profile is None when it is the default one."""
    runs = [h for h in run_lock.holders() if h.get("started") and "find.py" not in h.get("command", "")]
    if not runs:
        return [], None
    first = min(h["started"] for h in runs)
    lines, day = [], datetime.strptime(first[:10], "%Y-%m-%d")
    while day <= datetime.now():   # a run can go on past midnight, and the log has a file per day
        path = run_log._folder() / f"{day:%Y-%m-%d}.log"
        if path.exists():
            lines += path.read_text(encoding="utf-8", errors="replace").splitlines()
        day += timedelta(days=1)
    profile = next((m[1] for h in runs if (m := re.search(r"--profile[= ](\S+)", h.get("command", "")))), None)
    return still_open(lines, first), profile
