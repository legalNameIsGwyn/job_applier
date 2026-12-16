"""Two ways to ask a question in the middle of a run.

    ask(prompt)                   waits for you. Ctrl-C at the question stops the run (raises Abandon).
    timed_input(prompt, seconds)  gives up waiting: for unattended runs. Returns what you typed, or None when nobody
                                  answered: the time ran out, a stop was requested, or there is no terminal at all
                                  (a scheduled task). On Windows it reads the keyboard with msvcrt; elsewhere it uses
                                  select. Ctrl-C raises KeyboardInterrupt, like input().
"""

import os
import signal
import sys
import threading
import time

from runtime.stop_flag import Abandon, request_stop, stop_requested
from views import ui


def ask(prompt: str = "") -> str:
    """input() for questions asked during a run.

    Ctrl-C (or Ctrl-Z / a closed input) at the question asks the run to stop and raises Abandon.
    The soft-stop Ctrl-C is put back afterwards.
    """
    on_main = threading.current_thread() is threading.main_thread()
    previous = signal.signal(signal.SIGINT, signal.default_int_handler) if on_main else None
    try:
        return ui.ask(prompt)
    except (KeyboardInterrupt, EOFError):
        ui.show()
        request_stop()
        raise Abandon()
    finally:
        if on_main:
            signal.signal(signal.SIGINT, previous)


_WINDOWS = os.name == "nt"
POLL_SECONDS = 0.2


def has_terminal() -> bool:
    """True when someone could type an answer (a console is attached)."""
    return bool(sys.stdin and sys.stdin.isatty())


def timed_input(prompt: str, seconds: float, poll: float = POLL_SECONDS) -> str | None:
    """Your typed line, or None if nobody answered within `seconds` (or at once when there is no terminal)."""
    if seconds <= 0 or not has_terminal():
        return None
    sys.stdout.write(prompt)
    sys.stdout.flush()
    deadline = time.monotonic() + seconds
    text = _read_windows(deadline, poll) if _WINDOWS else _read_posix(deadline, poll)
    ui.show()   # ends the prompt line
    return text


def _read_windows(deadline: float, poll: float) -> str | None:
    import msvcrt
    typed: list[str] = []
    while time.monotonic() < deadline and not stop_requested():
        if not msvcrt.kbhit():
            time.sleep(poll)
            continue
        ch = msvcrt.getwch()
        if ch in ("\r", "\n"):
            return "".join(typed)
        if ch == "\x03":                  # Ctrl-C arrives as a character here
            raise KeyboardInterrupt
        if ch in ("\x00", "\xe0"):        # arrow and function keys come as two characters: ignore both
            msvcrt.getwch()
            continue
        if ch == "\b":
            if typed:
                typed.pop()
                sys.stdout.write("\b \b")
                sys.stdout.flush()
            continue
        typed.append(ch)
        sys.stdout.write(ch)
        sys.stdout.flush()
    return None


def _read_posix(deadline: float, poll: float) -> str | None:
    import select
    while time.monotonic() < deadline and not stop_requested():
        ready, _, _ = select.select([sys.stdin], [], [], poll)
        if ready:
            line = sys.stdin.readline()
            return line.rstrip("\r\n") if line else None   # an empty read means the input was closed
    return None
