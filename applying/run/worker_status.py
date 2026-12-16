"""The small file each application window keeps up to date, so the main window can show its progress."""

import json
import os
import time
from pathlib import Path


def write_status(path: Path, **fields) -> None:
    """Update a job's status file (written atomically so the main window never reads half of it)."""
    data = read_status(path)
    data.update(fields, updated=time.time())
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    for _ in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:   # the reader has it open for a moment
            time.sleep(0.1)


def read_status(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}
