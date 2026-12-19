"""Who the bot listens to and where it posts (data/discord.json), its token, and which messages it has posted."""

import json
import os
import time
from pathlib import Path

from config.settings import PROJECT_DIR

DATA = PROJECT_DIR / "data"
PID_FILE = "discord_bot.json"   # the bot that is running; not a *.lock file: it may run next to apply.py
TOKEN_FILES = ("discord_token.txt", "discord_token.txt.txt")   # Notepad can add a second .txt


def token(folder: Path = DATA) -> str:
    for name in TOKEN_FILES:
        path = folder / name
        if path.exists():
            text = path.read_text(encoding="utf-8-sig").strip()
            if text:
                return text
    raise SystemExit(f"[DISCORD] No bot token. Paste it into {folder / TOKEN_FILES[0]} (never into a chat or the code).")


def read(name: str, folder: Path = DATA) -> dict:
    try:
        found = json.loads((folder / name).read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def write(name: str, value: dict, folder: Path = DATA) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f"{name}.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(value, indent=2), encoding="utf-8")
    for attempt in range(100):   # Windows refuses while the other program is just reading the file: try again, for up to 2 s
        try:
            return os.replace(tmp, folder / name)
        except PermissionError:
            if attempt == 99:
                raise
            time.sleep(0.02)


def bot_running() -> bool:
    """Is the Discord bot on? Then questions go there, and no run waits for an answer in its terminal."""
    from runtime.run_lock import still_running
    info = read(PID_FILE)
    return bool(info) and still_running(info)


def who_and_where(folder: Path = DATA) -> tuple[int, int]:
    found = read("discord.json", folder)
    try:
        return int(found["user_id"]), int(found["channel_id"])
    except (KeyError, TypeError, ValueError):
        raise SystemExit("[DISCORD] Say who may use the bot and where it posts:  python -m tools.discord_bot --setup USER_ID CHANNEL_ID") from None
