"""Random pauses, so a run doesn't move like a machine. Only --full-auto uses the pauses between jobs and fields;
the LinkedIn cooldown is used there too. Every pause goes to the run log under PACING.

    between_jobs     JOB_PAUSE_SECONDS     random seconds after each application
    field_pause      FIELD_PAUSE_MS        random milliseconds after each field the filler fills
    linkedin_pause   LINKEDIN_CLICK_DELAY, and now and then LINKEDIN_LONG_PAUSE_SECONDS (chance LINKEDIN_LONG_PAUSE_CHANCE)
    cooldown         LINKEDIN_COOLDOWN_MINUTES   after a login wall or bot check

Waits honour pause and stop (runtime/control_file.py): a long wait ends at once when you stop the run.
There are no random clicks or mouse moves.
"""

import random
import time
from typing import Callable

import config.apply_settings as _cfg
from runtime import control_file, run_log
from console.lines import tag
from runtime.stop_flag import wait

SLICE_SECONDS = 5.0


def _pair(name: str, default) -> tuple[float, float] | None:
    """The (low, high) setting, or None when it is switched off (None, or a high of 0)."""
    value = getattr(_cfg, name, default)
    if value is None:
        return None
    try:
        low, high = float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError):
        return None
    low, high = min(low, high), max(low, high)
    return None if high <= 0 else (low, high)


def wait_for(seconds: float, why: str = "", clock: Callable[[], float] = time.time,
             waiter: Callable[[float], bool] = wait) -> bool:
    """Wait `seconds`, honouring pause and stop. True = the time passed. False = stop."""
    end = clock() + seconds
    while True:
        left = end - clock()
        if left <= 0:
            return True
        if not control_file.checkpoint(f"while waiting ({why})" if why else "while waiting"):
            return False
        if waiter(min(left, SLICE_SECONDS)):
            return False


def between_jobs(unattended: bool, waiter=None) -> bool:
    """Pause after an application. True = carry on, False = stop."""
    limits = _pair("JOB_PAUSE_SECONDS", (15, 60)) if unattended else None
    if not limits:
        return True
    seconds = random.uniform(*limits)
    run_log.log("PACING", "pause between jobs", seconds=round(seconds, 1))
    return (waiter or wait_for)(seconds, "between jobs")


def field_pause(frame, unattended: bool) -> None:
    """Pause after a field is filled (the page's own clock, so the browser keeps working while it waits)."""
    limits = _pair("FIELD_PAUSE_MS", (150, 700)) if unattended else None
    if not limits:
        return
    ms = int(random.uniform(*limits))
    run_log.log("PACING", "pause after a field", ms=ms)
    try:
        frame.wait_for_timeout(ms)
    except Exception:
        time.sleep(ms / 1000)


def linkedin_pause() -> float:
    """Seconds to wait before the next LinkedIn posting: the usual random pause, and now and then a much longer one."""
    usual = _pair("LINKEDIN_CLICK_DELAY", (8, 20)) or (8.0, 20.0)
    seconds, kind = random.uniform(*usual), "usual"
    chance = float(getattr(_cfg, "LINKEDIN_LONG_PAUSE_CHANCE", 0.2) or 0)
    long_pause = _pair("LINKEDIN_LONG_PAUSE_SECONDS", (60, 180))
    if long_pause and random.random() < chance:
        seconds, kind = random.uniform(*long_pause), "long"
    run_log.log("PACING", "pause between LinkedIn postings", seconds=round(seconds, 1), kind=kind)
    return seconds


def cooldown(why: str, waiter=None) -> bool:
    """After a LinkedIn login wall or bot check: wait LINKEDIN_COOLDOWN_MINUTES (random). True = carry on, False = stop."""
    limits = _pair("LINKEDIN_COOLDOWN_MINUTES", (20, 60)) or (20.0, 60.0)
    minutes = random.uniform(*limits)
    tag("LINKEDIN", f"{why}: waiting {minutes:.0f} min before trying again (pause or stop works while waiting).", "warn")
    run_log.log("PACING", "cooldown", minutes=round(minutes, 1), why=why)
    return (waiter or wait_for)(minutes * 60, "LinkedIn cooldown")
