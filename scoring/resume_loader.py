"""Your resume (resume.json of the active profile)."""

import functools
import json

from config.settings import RESUME_FILE


@functools.lru_cache(maxsize=1)
def load_resume() -> dict:
    """Load resume data from JSON file (cached after the first read)."""
    with open(RESUME_FILE, "r", encoding="utf-8") as f:
        return json.load(f)
