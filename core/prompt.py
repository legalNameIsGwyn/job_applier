"""Ask a question and give up waiting: input() with a time limit, for unattended runs.

timed_input(prompt, seconds) shows the prompt and waits up to `seconds` for you to type a line and press Enter.
It returns what you typed, or None when nobody answered: the time ran out, a stop was requested, or there is no
terminal at all (a scheduled task). On Windows it reads the keyboard with msvcrt; elsewhere it uses select.
Ctrl-C raises KeyboardInterrupt, like input().
"""

import os
import sys
import time

from core.stop import stop_requested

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
    print()   # ends the prompt line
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