"""The unattended loop (apply.py --full-auto): apply, scrape, repeat.

    apply stage   passes of applying.run_pass.run() until one handles nothing (every job it touches gets a status, so this ends)
    scrape        the same as python find.py (scrape, filter, score, make documents). How many jobs it scored for the
                  first time decides what happens next.
    nothing new   the next scrape waits LOOP_BACKOFF_START_MINUTES (60), then double that each time it happens again,
                  up to LOOP_BACKOFF_MAX_MINUTES (360). New jobs, or a pass that handled a job, set it back to the start.
    minimum gap   a scrape never starts sooner than SCRAPE_MIN_GAP_MINUTES (15) after the previous one started.
    trouble       a pass reports too many failures in a row (a browser or internet problem): the apply stage ends,
                  the loop waits like it does for "nothing new" and tries the apply stage again. No scrape that time.

The wait and the time of the next scrape are saved per profile in LOOP_STATE_FILE, so a restart or a crash does not
scrape again at once. Pause and stop (runtime/control_file.py) are checked between every step and while waiting.
circuit breaker  LOOP_BREAKER_FAILURES (5) failures in a row (scrape crashes, apply stages with trouble) end the run with
                 exit code 1. A scrape that works starts the count over. A scrape that crashes alone is retried after the backoff.
--cycles N ends the run after the Nth scrape and the apply stage that follows it (0 = apply to what is there, no scrape).
This module does not import apply.py or find.py: it is given the two functions to call.
"""

import time
from dataclasses import dataclass
from typing import Callable

import config.apply_settings as _cfg
from applying.run.loop_state import load_state, loop_setting, save_state, time_text
from runtime import control_file, run_log
from runtime.stop_flag import request_stop, stop_requested, stop_requests, wait
from views import ui

MAX_PASSES = 100        # a safety stop for one apply stage (a pass handles up to --top jobs)
SLICE_SECONDS = 10.0    # a wait is cut into pieces this long, so pause and stop are noticed


@dataclass
class PassResult:
    """What one apply pass reports back to the loop."""
    handled: int = 0        # jobs that got a status this pass (filled, applied, skipped, opened, closed or parked)
    trouble: bool = False   # too many failures in a row
    stopped: bool = False   # Ctrl-C or a stop request ended the pass


def wait_for(seconds: float, clock: Callable[[], float] = time.time, waiter: Callable[[float], bool] = wait) -> bool:
    """Wait `seconds`, honouring pause and stop. True = the time passed. False = stop."""
    end = clock() + seconds
    while True:
        left = end - clock()
        if left <= 0:
            return True
        if not control_file.checkpoint("while waiting"):
            return False
        if waiter(min(left, SLICE_SECONDS)):
            return False


def apply_stage(apply_pass: Callable[[], PassResult]) -> tuple[int, bool, bool]:
    """Passes until one handles nothing. Returns (jobs handled, trouble, stopped)."""
    total, passes = 0, 0
    while passes < MAX_PASSES:
        if not control_file.checkpoint(f"before apply pass {passes + 1}"):
            return total, False, True
        result = apply_pass()
        passes += 1
        total += result.handled
        run_log.log("LOOP", "apply pass", number=passes, handled=result.handled, trouble=result.trouble, stopped=result.stopped)
        if result.stopped or stop_requested():
            return total, False, True
        if result.trouble:
            return total, True, False
        if result.handled == 0:
            break
    else:
        ui.tag("LOOP", f"apply stage stopped after {MAX_PASSES} passes (a safety limit).", "warn")
    ui.tag("LOOP", f"apply stage done: {total} job(s) in {passes} pass(es).")
    return total, False, False


def run_loop(apply_pass: Callable[[], PassResult], scrape: Callable[[], int], profile: str, cycles: int | None = None,
             clock: Callable[[], float] = time.time, waiter: Callable[[float], bool] = wait,
             on_cycle: Callable[[], object] | None = None) -> bool:
    """Apply, scrape, repeat until stopped (or `cycles` scrapes are done).

    Returns True when the run ended normally (you stopped it, or --cycles was reached) and False when the circuit
    breaker ended it (LOOP_BREAKER_FAILURES failures in a row: scrape crashes or apply stages with trouble; the caller
    exits with code 1). A failure streak starts over when a scrape completes. `on_cycle` is called at the start of
    every cycle (apply.py uses it to give the cycle its LinkedIn allowance)."""
    start = loop_setting("LOOP_BACKOFF_START_MINUTES", 60)
    cap = loop_setting("LOOP_BACKOFF_MAX_MINUTES", 360)
    gap = loop_setting("SCRAPE_MIN_GAP_MINUTES", 15)
    breaker = getattr(_cfg, "LOOP_BREAKER_FAILURES", 5)   # None = the breaker is off
    state = load_state(profile)
    run_log.log("LOOP", "start", profile=profile, cycles=cycles, backoff_minutes=state["backoff_minutes"],
               breaker=breaker, next_scrape_at=time_text(state["next_scrape_at"]) if state["next_scrape_at"] else None)
    scrapes = 0
    failures = 0                  # failures since the last scrape that worked
    last_scrape_failed = False

    def breaker_trips(reason: str) -> bool:
        """Count a failure. True = the breaker is open: the run must end."""
        nonlocal failures
        failures += 1
        run_log.log("LOOP", "failure", reason=reason, in_a_row=failures, breaker=breaker)
        if breaker and failures >= int(breaker):
            ui.tag("LOOP", f"circuit open: {failures} failures in a row (last: {reason}). Ending the run; fix the cause and start it again.", "bad")
            run_log.log("LOOP", "circuit open", failures=failures, reason=reason)
            return True
        return False

    while True:
        if on_cycle is not None:
            on_cycle()
        total, trouble, stopped = apply_stage(apply_pass)
        if stopped:
            return True
        if trouble:
            if breaker_trips("apply stage had too many failures"):
                return False
            minutes = state["backoff_minutes"]
            state["backoff_minutes"] = min(minutes * 2, cap)
            save_state(profile, state)
            ui.tag("LOOP", f"too many failures in a row: waiting {minutes:g} min, then the apply stage runs again (no scrape).", "bad")
            if not wait_for(minutes * 60, clock, waiter):
                return True
            continue
        if total > 0 and state["backoff_minutes"] != start:
            state["backoff_minutes"] = start
            save_state(profile, state)
        if cycles is not None and scrapes >= cycles:
            ui.tag("LOOP", f"done: {scrapes} scrape(s), as asked with --cycles.")
            return not last_scrape_failed
        remaining = state["next_scrape_at"] - clock()
        if remaining > 0:
            ui.tag("LOOP", f"next scrape not before {time_text(state['next_scrape_at'])}: waiting {remaining / 60:.0f} min.")
            if not wait_for(remaining, clock, waiter):
                return True
        if not control_file.checkpoint("before the scrape"):
            return True
        state["next_scrape_at"] = clock() + gap * 60       # the minimum gap counts from the start, even if the scrape crashes
        save_state(profile, state)
        before = stop_requests()
        ui.tag("LOOP", "scraping (the same as python find.py).")
        try:
            new = scrape()
        except Exception as e:                              # a crash is a failure, not the end of an always-on run
            scrapes += 1
            last_scrape_failed = True
            message = " ".join(str(e).split())[:200]
            run_log.log("ERROR", "scrape failed", error=type(e).__name__, message=message)
            ui.tag("LOOP", f"the scrape failed ({type(e).__name__}: {message}).", "bad")
            if breaker_trips("scrape crashed"):
                return False
            minutes = state["backoff_minutes"]
            state["next_scrape_at"] = max(state["next_scrape_at"], clock() + minutes * 60)
            state["backoff_minutes"] = min(minutes * 2, cap)
            save_state(profile, state)
            ui.tag("LOOP", f"trying again not before {time_text(state['next_scrape_at'])}.", "warn")
            continue
        scrapes += 1
        last_scrape_failed = False
        failures = 0                                        # a scrape that worked ends a failure streak
        if stop_requests() > before:                        # find.py clears the stop flag itself, so count the requests
            request_stop()
            ui.tag("LOOP", "stop requested during the scrape: ending the run.", "warn")
            return True
        if not control_file.checkpoint("after the scrape"):
            return True
        if new > 0:
            state["backoff_minutes"] = start
            ui.tag("LOOP", f"{new} new job(s): back to the apply stage.")
        else:
            minutes = state["backoff_minutes"]
            state["next_scrape_at"] = max(state["next_scrape_at"], clock() + minutes * 60)
            state["backoff_minutes"] = min(minutes * 2, cap)
            ui.tag("LOOP", f"nothing new: the next scrape is not before {time_text(state['next_scrape_at'])} ({minutes:g} min).")
        save_state(profile, state)
