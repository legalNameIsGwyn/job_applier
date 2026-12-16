"""The answers you typed before (learned_answers.json): reading them, and remembering a new one."""

import json
import os
from pathlib import Path

from runtime import run_log
from views import ui


def load_learned(file: Path) -> dict:
    """{question: answer} from the learned-answers file. Empty when there is none, or it can't be read."""
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def remember(file: Path, key: str, value: str) -> dict:
    """Save one answer you typed. Returns every learned answer, including the ones other windows saved meanwhile."""
    current = load_learned(file)   # read again first so answers saved by other windows aren't lost
    current[key] = value
    try:
        tmp = file.with_name(f"{file.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(current, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, file)
        run_log.log("ANSWER", "saved to learned answers", question=key)
    except OSError as e:
        ui.show(f"  (could not save the answer: {e})")
    return current
