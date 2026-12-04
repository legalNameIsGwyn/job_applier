"""Daily counters and limits, kept in a small file (data/daily_counts.json) that starts over each day.

    LinkedIn opens   pages opened in your logged-in browser to find an employer link. One ceiling for the whole
                     machine (LINKEDIN_DAILY_MAX), because it is one LinkedIn account, shared by every profile
                     and every run, attended or not. In a --full-auto run each cycle (one apply stage of the loop)
                     may also open only LINKEDIN_OPENS_PER_CYCLE pages, so the opens are spread over the day.
    applications     jobs filled or applied to, per profile and per site, for the optional caps DAILY_APPLY_CAP
                     and SITE_DAILY_CAPS.

The day changes at local midnight. Nothing here raises: a counter problem must not break a run (it is logged).
Every count and every refusal goes to the run log under BUDGET.
"""

import json
import os
import random
from datetime import date
from pathlib import Path

import config.apply_settings as _cfg
from core import runlog

LINKEDIN_OPENS = "linkedin_opens"
_cycle_left: int | None = None   # None = no per-cycle limit (attended runs)


def _setting(name: str, default):
    return getattr(_cfg, name, default)


def path() -> Path:
    return Path(_setting("DAILY_COUNTS_FILE", _cfg.PROJECT_DIR / "data" / "daily_counts.json"))


def _today() -> str:
    return date.today().isoformat()


def _read() -> dict:
    """{key: count} for today. A file from another day is ignored (and replaced at the next write)."""
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("date") == _today() and isinstance(data.get("counts"), dict):
            return {str(k): int(v) for k, v in data["counts"].items()}
    except (OSError, ValueError, TypeError):
        pass
    return {}


def count(key: str) -> int:
    return _read().get(key, 0)


def add(key: str, n: int = 1) -> int:
    """Add to today's count for `key` and return the new total."""
    counts = _read()
    counts[key] = counts.get(key, 0) + n
    try:
        target = path()
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"date": _today(), "counts": counts}, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, target)
    except Exception as e:
        runlog.log("ERROR", "daily count not saved", key=key, message=str(e))
    runlog.log("BUDGET", "count", key=key, today=counts[key])
    return counts[key]


# ------------------------------------------------------------------------------- LinkedIn opens

def _pair(name: str, default: tuple) -> tuple:
    value = _setting(name, default)
    try:
        low, high = float(value[0]), float(value[1])
        return (low, high) if low <= high else (high, low)
    except (TypeError, ValueError, IndexError):
        return default


def start_cycle() -> int | None:
    """--full-auto: a new cycle begins. Picks how many LinkedIn pages it may open (random between the two numbers)."""
    global _cycle_left
    low, high = _pair("LINKEDIN_OPENS_PER_CYCLE", (3, 6))
    _cycle_left = random.randint(int(low), int(high))
    runlog.log("BUDGET", "cycle started", linkedin_opens_allowed=_cycle_left, linkedin_opens_today=count(LINKEDIN_OPENS))
    return _cycle_left


def end_cycles() -> None:
    """Back to no per-cycle limit (used by tests)."""
    global _cycle_left
    _cycle_left = None


def linkedin_allowance() -> int:
    """How many LinkedIn pages may be opened right now: the smaller of what is left today and what is left this cycle."""
    left = []
    ceiling = _setting("LINKEDIN_DAILY_MAX", 35)
    if ceiling is not None:
        left.append(max(0, int(ceiling) - count(LINKEDIN_OPENS)))
    if _cycle_left is not None:
        left.append(max(0, _cycle_left))
    return min(left) if left else 10 ** 6


def take_linkedin_open() -> bool:
    """Count one LinkedIn page open. False = not allowed right now (nothing is counted, nothing may be opened)."""
    global _cycle_left
    if linkedin_allowance() <= 0:
        ceiling = _setting("LINKEDIN_DAILY_MAX", 35)
        today = count(LINKEDIN_OPENS)
        why = "daily ceiling reached" if ceiling is not None and today >= int(ceiling) else "this cycle's opens are used up"
        runlog.log("BUDGET", "LinkedIn open refused", why=why, today=today, ceiling=ceiling, cycle_left=_cycle_left)
        return False
    add(LINKEDIN_OPENS)
    if _cycle_left is not None:
        _cycle_left -= 1
    return True


def linkedin_limit_reason() -> str:
    """Words for the screen when linkedin_allowance() is 0."""
    ceiling = _setting("LINKEDIN_DAILY_MAX", 35)
    if ceiling is not None and count(LINKEDIN_OPENS) >= int(ceiling):
        return f"the daily LinkedIn limit ({ceiling} pages) is reached; it starts over at midnight"
    return "this cycle's LinkedIn pages are used up; the next cycle gets a new allowance"


# ------------------------------------------------------------------------------- application caps

def _apply_key(profile: str, ats: str | None = None) -> str:
    return f"apply:{profile}" + (f":{ats}" if ats else "")


def cap_reason(profile: str, ats: str | None) -> tuple[str, bool] | None:
    """(why, whole_day) when today's cap stops this job, else None. whole_day is True for the all-sites cap."""
    daily = _setting("DAILY_APPLY_CAP", None)
    if daily is not None and count(_apply_key(profile)) >= int(daily):
        return f"the daily cap of {daily} application(s) is reached", True
    caps = _setting("SITE_DAILY_CAPS", {}) or {}
    site_cap = caps.get(ats) if ats else None
    if site_cap is not None and count(_apply_key(profile, ats)) >= int(site_cap):
        return f"the daily cap of {site_cap} for {ats} is reached", False
    return None


def record_apply(profile: str, ats: str | None) -> None:
    """A job was filled or applied to: it counts toward today's caps."""
    add(_apply_key(profile))
    if ats:
        add(_apply_key(profile, ats))


def describe() -> list[str]:
    """Lines for  python -m tools.control status."""
    counts = _read()
    ceiling = _setting("LINKEDIN_DAILY_MAX", 35)
    lines = [f"LinkedIn pages opened today: {counts.get(LINKEDIN_OPENS, 0)} of " + (str(ceiling) if ceiling is not None else "no limit")]
    daily = _setting("DAILY_APPLY_CAP", None)
    profiles = sorted({k.split(":")[1] for k in counts if k.startswith("apply:")})
    for name in profiles:
        sites = ", ".join(f"{k.split(':')[2]} {v}" for k, v in sorted(counts.items()) if k.startswith(f"apply:{name}:"))
        lines.append(f"applications today ({name}): {counts.get(_apply_key(name), 0)}"
                     + (f" of {daily}" if daily is not None else "") + (f"  ({sites})" if sites else ""))
    return lines
