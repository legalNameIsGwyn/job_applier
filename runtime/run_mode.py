"""How this run behaves when it gets stuck: unattended or not, park the job or ask you.

set_full_auto(True) is called once at the start of apply.py --full-auto. After that nothing in the run may ask you
anything: blockers park the job (applying/park_reasons.py), and the "park these now?" question is skipped. Everything else
asks full_auto() when it needs to know.

set_parking() decides for a run whether a blocked job is parked. If nobody calls it, PARK_BLOCKED in
config/apply_settings.py decides.
"""

from contextlib import contextmanager

import config.apply_settings as _cfg
from runtime import run_log

_on = False


def set_full_auto(on: bool) -> None:
    """Switch unattended mode on for this run. It also turns parking on, so nothing asks you."""
    global _on
    _on = bool(on)
    if _on:
        set_parking(True)
    run_log.log("RUN", "full-auto on" if _on else "full-auto off")


def full_auto() -> bool:
    return _on


_approving = False


def set_approving(on: bool) -> None:
    """You look at each filled form and approve it before Submit (remote/send_one.py), so drafts and doubts don't park the job."""
    global _approving
    _approving = bool(on)


def approving() -> bool:
    return _approving


_parking: bool | None = None   # None = use PARK_BLOCKED from config/apply_settings.py


def set_parking(on: bool | None) -> None:
    """Choose for this run: True = park blocked jobs, False = ask you, None = go back to the config value."""
    global _parking
    _parking = on


def parking_enabled() -> bool:
    return bool(getattr(_cfg, "PARK_BLOCKED", True)) if _parking is None else _parking


@contextmanager
def asking_you():
    """While this is open, a blocked job asks you instead of being parked: you just answered a question, so you are here."""
    global _parking
    before, _parking = _parking, False
    try:
        yield
    finally:
        _parking = before
