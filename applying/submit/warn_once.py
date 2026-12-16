"""Says once per run that a submit setting has a value it can't have."""

from runtime import run_log
from views import ui

_warned: set[str] = set()


def warn_once(key: str, text: str) -> None:
    if key not in _warned:
        _warned.add(key)
        ui.tag("POLICY", text, "warn")
        run_log.log("POLICY", "bad setting", message=text)
