"""When the next scrape may start and how long to wait after that, saved per profile so a restart doesn't scrape again at once."""

import json
import os
from datetime import datetime
from pathlib import Path

import config.apply_settings as _cfg
from runtime import run_log


def loop_setting(name: str, default: float) -> float:
    return float(getattr(_cfg, name, default))


def time_text(seconds: float) -> str:
    return f"{datetime.fromtimestamp(seconds):%Y-%m-%d %H:%M}"


def state_path() -> Path:
    return Path(getattr(_cfg, "LOOP_STATE_FILE", _cfg.PROJECT_DIR / "data" / "loop_state.json"))


def _read_all() -> dict:
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_state(profile: str) -> dict:
    """{'backoff_minutes': the next wait, 'next_scrape_at': earliest time of the next scrape (seconds since 1970)}"""
    saved = _read_all().get(profile)
    saved = saved if isinstance(saved, dict) else {}
    try:
        backoff = float(saved.get("backoff_minutes") or loop_setting("LOOP_BACKOFF_START_MINUTES", 60))
        next_at = float(saved.get("next_scrape_at") or 0)
    except (TypeError, ValueError):
        backoff, next_at = loop_setting("LOOP_BACKOFF_START_MINUTES", 60), 0.0
    return {"backoff_minutes": backoff, "next_scrape_at": next_at}


def save_state(profile: str, state: dict) -> None:
    """Never raises: losing the saved wait only means one extra scrape after a restart."""
    try:
        everything = _read_all()
        everything[profile] = {"backoff_minutes": state["backoff_minutes"], "next_scrape_at": state["next_scrape_at"],
                               "next_scrape_text": time_text(state["next_scrape_at"]) if state["next_scrape_at"] else ""}
        target = state_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(everything, indent=2), encoding="utf-8")
        os.replace(tmp, target)
    except Exception as e:
        run_log.log("ERROR", "loop state not saved", message=str(e))
        return
    run_log.log("LOOP", "state saved", profile=profile, backoff_minutes=state["backoff_minutes"],
               next_scrape_at=time_text(state["next_scrape_at"]) if state["next_scrape_at"] else None)


def describe_states() -> list[str]:
    """One line per profile with saved loop state (shown by python -m tools.control status)."""
    lines = []
    for profile, saved in sorted(_read_all().items()):
        if isinstance(saved, dict):
            when = saved.get("next_scrape_text") or "no scrape waiting"
            lines.append(f"{profile}: next scrape not before {when}; the wait after a scrape with nothing new is "
                         f"{float(saved.get('backoff_minutes') or 0):g} min")
    return lines
