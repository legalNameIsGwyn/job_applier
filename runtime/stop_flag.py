"""A shared "please stop" flag for long loops.

Ctrl-C (runtime/soft_ctrl_c.py) and the control file set it. Loops that can stop early check it, and their waits use
wait() so they wake up at once instead of sleeping it out.
"""

import threading

_STOP = threading.Event()
_REQUESTS = 0   # how many times a stop was asked for; reset() does not clear it (the unattended loop reads it)


class Abandon(Exception):
    """Raised by ask() when you press Ctrl-C at a question: drop what is being made and stop."""


def request_stop() -> None:
    """Ask the running loop to stop at the next safe point."""
    global _REQUESTS
    _REQUESTS += 1
    _STOP.set()


def stop_requests() -> int:
    """How many stop requests there have been since the program started, even ones reset() cleared."""
    return _REQUESTS


def stop_requested() -> bool:
    return _STOP.is_set()


def reset() -> None:
    """Clear the flag (done after a stopped stage has been handled)."""
    _STOP.clear()


def wait(seconds: float) -> bool:
    """Sleep up to `seconds`, waking at once if a stop is requested. True means: stop now."""
    return _STOP.wait(seconds)
