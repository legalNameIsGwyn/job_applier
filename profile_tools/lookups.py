"""Looking things up about a profile: a setting's value, its resume, its documents and its scored jobs."""

import importlib
import sqlite3
from pathlib import Path

import config.settings as S
from config import profile_loader as PL

DB_PATH = S.DB_PATH
GENERIC = "_generic"


def default_value(key: str):
    """The shared default of a setting (None if it doesn't exist)."""
    stem = PL.known_names().get(key)
    if stem is None:
        return None
    return getattr(importlib.import_module(f"config.{stem}"), key, None)


def effective(res, key: str):
    return res.overrides[key] if res is not None and key in res.overrides else default_value(key)


def resume_path(name: str, res=None) -> Path:
    path = Path(res.overrides["RESUME_FILE"]) if res is not None and "RESUME_FILE" in res.overrides \
        else PL.profile_dir(name) / "resume.json"
    return path if path.is_absolute() else PL.PROJECT_DIR / path


def application_count(name: str) -> int:
    folder = PL.profile_dir(name) / "applications"
    return sum(1 for p in folder.iterdir() if p.is_dir()) if folder.is_dir() else 0


def db_counts() -> dict:
    """{profile name: jobs it has scored}, read without changing the database."""
    try:
        con = sqlite3.connect(Path(DB_PATH).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            return dict(con.execute("SELECT p.name, COUNT(js.id) FROM profiles p "
                                    "LEFT JOIN job_scores js ON js.profile_id = p.id GROUP BY p.id").fetchall())
        finally:
            con.close()
    except sqlite3.Error:
        return {}
