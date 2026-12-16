"""Says once per run that a submit setting has a value it can't have."""

from console.lines import tag
from runtime import run_log

_warned: set[str] = set()


def warn_once(key: str, text: str) -> None:
    if key not in _warned:
        _warned.add(key)
        tag("POLICY", text, "warn")
        run_log.log("POLICY", "bad setting", message=text)
