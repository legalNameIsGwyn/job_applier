"""Which profile this run reads and writes.

The active profile is the one the config files loaded (--profile or DEFAULT_PROFILE); select_profile checks it against
the database and makes sure the database has a row for it. A profile exists when profiles/<name>/profile.py exists; its
database row is added on first use.
"""

from sqlalchemy import select

from config.settings import ACTIVE_PROFILE, DB_PATH
from console.lines import tag
from db.engine import create_tables, get_engine, session_scope
from db.models import Profile

_active_name: str | None = None


def get_or_create_profile(session, name: str) -> Profile:
    profile = session.scalar(select(Profile).where(Profile.name == name))
    if profile is None:
        profile = Profile(name=name)
        session.add(profile)
        session.flush()
    return profile


def active_profile_name() -> str:
    return _active_name or ACTIVE_PROFILE


def set_active_profile(name: str) -> None:
    global _active_name
    _active_name = name


def current_profile_id(session) -> int:
    pid = session.scalar(select(Profile.id).where(Profile.name == active_profile_name()))
    if pid is None:
        raise LookupError(f"profile '{active_profile_name()}' is not in the database "
                          "(call db.active_profile.select_profile first)")
    return pid


def select_profile(name: str | None = None, db_path=DB_PATH) -> str:
    """Confirm the profile for this run and make sure the database knows it.

    The settings were loaded for ACTIVE_PROFILE before any script started, so asking for a different
    one here would score jobs with one profile's prompts and save them under another's name. That is
    refused rather than guessed at.
    """
    name = name or ACTIVE_PROFILE
    if ACTIVE_PROFILE == "_defaults":
        raise SystemExit("[PROFILE] This command needs a real profile, but none was loaded. "
                         "Pass --profile NAME, or set DEFAULT_PROFILE in config/settings.py.")
    if name != ACTIVE_PROFILE:
        raise SystemExit(f"[PROFILE] The settings were loaded for '{ACTIVE_PROFILE}', not '{name}'. "
                         "Type the full option --profile NAME (argparse abbreviations like --prof aren't seen by the config loader).")
    create_tables(get_engine(db_path))
    with session_scope(db_path) as s:
        if s.scalar(select(Profile.id).where(Profile.name == name)) is None:
            s.add(Profile(name=name))
            tag("PROFILE", f"First use of '{name}': added it to the database.")
    set_active_profile(name)
    return name
