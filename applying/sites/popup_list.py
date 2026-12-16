"""The popups you told the program how to answer (data/popups.json), and which buttons it may never press.

Each entry is {"site": "workforcenow.adp.com", "text": "words from the popup", "button": "the button to press"}.
An empty site means every site. Add and remove them with  python -m tools.popups
"""

import json
import os
import re

from config.apply_settings import LEARNED_ANSWERS_FILE

POPUPS_FILE = LEARNED_ANSWERS_FILE.with_name("popups.json")
TEXT_LENGTH = 120   # how much of a popup's text is remembered: enough to tell it from another one

# Buttons that send something or sign you in are yours to press, whatever an entry says.
NEVER_PRESS = re.compile(r"\b(submit|send|pay|buy|purchase|delete|withdraw|sign (in|up|on)|log ?in|register|create (an )?account)\b", re.I)


def plain(text: str) -> str:
    return " ".join((text or "").lower().split())


def load() -> list[dict]:
    try:
        saved = json.loads(POPUPS_FILE.read_text(encoding="utf-8"))
        return [e for e in saved if isinstance(e, dict) and e.get("text") and e.get("button")]
    except (OSError, ValueError, TypeError):
        return []


def _save(entries: list[dict]) -> None:
    POPUPS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = POPUPS_FILE.with_name(f"{POPUPS_FILE.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, POPUPS_FILE)


def add(site: str, text: str, button: str) -> dict:
    """Remember a popup. Replaces an entry for the same popup on the same site. Raises ValueError when it can't be used."""
    entry = {"site": site.strip().lower(), "text": " ".join(text.split())[:TEXT_LENGTH], "button": " ".join(button.split())}
    if len(plain(entry["text"])) < 8:
        raise ValueError("give at least 8 letters of the popup's text, so it can't be mistaken for another one")
    if not entry["button"]:
        raise ValueError("say which button to press")
    if NEVER_PRESS.search(entry["button"]):
        raise ValueError(f"{entry['button']!r} sends something or signs you in, so that button stays yours to press")
    same = (entry["site"], plain(entry["text"]))
    _save([e for e in load() if (e.get("site", ""), plain(e["text"])) != same] + [entry])
    return entry


def remove(number: int) -> dict:
    """Forget entry `number` (1 = the first one listed)."""
    entries = load()
    if not 1 <= number <= len(entries):
        raise ValueError(f"there is no popup number {number}")
    gone = entries.pop(number - 1)
    _save(entries)
    return gone


def button_for(site: str, popup_text: str) -> str | None:
    """The button you chose for this popup on this site, or None."""
    text = plain(popup_text)
    for entry in load():
        if entry.get("site", "") in ("", site.lower()) and plain(entry["text"]) in text:
            return entry["button"]
    return None
