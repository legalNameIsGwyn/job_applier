"""python -m tools.profile rename OLD NEW: moves the folder and keeps the scores, ratings and history."""

import re
import shutil
import sqlite3

import config.settings as S
from config import profile_loader as PL
from console.colors import good, paint, warn
from console.prompts import confirm_with_default
from profile_tools.lookups import application_count, db_counts, DB_PATH
from profile_tools.terminal import fail


def cmd_rename(old: str, new: str) -> None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", new):
        fail("Profile names use lowercase letters, digits, - and _, and can't start with _.")
    if old.startswith("_"):
        fail("Templates (names starting with _) can't be renamed.")
    if not PL.profile_dir(old).is_dir():
        fail(f"No folder profiles\\{old}\\.")
    if PL.profile_dir(new).exists():
        fail(f"profiles\\{new}\\ already exists.")
    counts = db_counts()
    if new in counts:
        fail(f"The database already has data for a profile called '{new}'.")
    print(f"Rename {paint(old, 'magenta', True)} to {paint(new, 'magenta', True)}: moves profiles\\{old}\\ "
          f"({application_count(old)} application folder(s)) and re-labels {counts.get(old, 0)} scored job(s), "
          "its ratings and its calibration history. Nothing is deleted.")
    if not confirm_with_default("Continue?"):
        raise SystemExit("Cancelled. Nothing was changed.")
    shutil.move(str(PL.profile_dir(old)), str(PL.profile_dir(new)))
    try:
        con = sqlite3.connect(DB_PATH)
        try:
            has_table = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='profiles'").fetchone()
            if has_table:   # a fresh database has nothing to relabel
                with con:
                    con.execute("UPDATE profiles SET name = ? WHERE name = ?", (new, old))
        finally:
            con.close()
    except sqlite3.Error as e:   # put the folder back so the two stay in step
        shutil.move(str(PL.profile_dir(new)), str(PL.profile_dir(old)))
        fail(f"The database couldn't be updated ({e}); the folder was moved back. Nothing changed.")
    print(good(f"Renamed to '{new}'."))
    for other in PL.list_profiles(include_templates=True):
        text = PL.profile_file(other).read_text(encoding="utf-8")
        if re.search(rf"""EXTENDS\s*=\s*['"]{re.escape(old)}['"]""", text):
            print(warn(f"profiles\\{other}\\profile.py still says EXTENDS = \"{old}\"; change it to \"{new}\"."))
    if S.DEFAULT_PROFILE == old:
        print(warn(f"DEFAULT_PROFILE in config\\settings.py is still \"{old}\"; change it to \"{new}\"."))
