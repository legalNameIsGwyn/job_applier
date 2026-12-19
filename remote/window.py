"""A program in a terminal window of its own, that you can watch, stop with Ctrl-C there, or stop from Discord.

open_window(title, command) starts  python -m remote.window FILE  in a new window. That runs the command in the same window,
so you see everything it prints, and keeps the window open when it ends. They talk through small files in data/windows/:

    ID.json    {"title", "command"}        ID.stop    the bot asks it to stop: the same as Ctrl-C in the window
    ID.done    the command's exit code
"""

import ctypes
import json
import os
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path

from config.settings import PROJECT_DIR
from runtime.exit_codes import EXIT_ERROR, EXIT_NAMES

FOLDER = PROJECT_DIR / "data" / "windows"
KILL_AFTER_SECONDS = 20    # a stop that isn't obeyed by then ends the program the hard way


class Window:
    """The bot's side: look whether it ended, or stop it."""

    def __init__(self, file: Path, process: subprocess.Popen):
        self.file, self.process, self.returncode = file, process, None

    def poll(self) -> int | None:
        """The command's exit code, or None while it runs. Closing the window ends it too."""
        if self.returncode is None:
            gone = self.process.poll() is not None   # looked at first, so a code written just before it went is not missed
            try:
                self.returncode = int(self.file.with_suffix(".done").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.returncode = EXIT_ERROR if gone else None
        return self.returncode

    def stop(self) -> None:
        self.file.with_suffix(".stop").write_text("stop", encoding="utf-8")


def _forget_old() -> None:
    for path in FOLDER.glob("*.*"):
        try:
            if time.time() - path.stat().st_mtime > 7 * 24 * 3600:
                path.unlink()
        except OSError:
            pass


def open_window(title: str, command: list[str]) -> Window:
    """Start `python *command` in a new terminal window."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    _forget_old()
    file = FOLDER / f"{secrets.token_hex(6)}.json"
    file.write_text(json.dumps({"title": title, "command": command}), encoding="utf-8")
    process = subprocess.Popen([sys.executable, "-m", "remote.window", str(file)], cwd=str(PROJECT_DIR),
                               creationflags=subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0)
    return Window(file, process)


def watch(file: Path, child: subprocess.Popen) -> int:
    """Wait for the command, passing on a stop from Discord. Returns its exit code."""
    stop, asked = file.with_suffix(".stop"), None
    while child.poll() is None:
        if asked is None and stop.exists():
            asked = time.time()
            print("\n   Stop from Discord.", flush=True)
            if os.name == "nt":
                os.kill(0, signal.CTRL_C_EVENT)    # Ctrl-C for everything in this window
            else:
                child.send_signal(signal.SIGINT)
        if asked is not None and time.time() - asked > KILL_AFTER_SECONDS:
            print("   It didn't stop, so it is ended now.", flush=True)
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True)   # with the browser it opened
            else:
                child.kill()
            child.wait()
            break
        time.sleep(0.3)
    return child.returncode


def main() -> None:
    file = Path(sys.argv[1])
    what = json.loads(file.read_text(encoding="utf-8"))
    signal.signal(signal.SIGINT, lambda *_: None)   # Ctrl-C is for the command; this only waits for it
    if os.name == "nt":
        ctypes.windll.kernel32.SetConsoleTitleW(what["title"])
        ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)   # Ctrl-C can be switched off by whatever started the bot: on again
    print(f"   {what['title']}\n   Ctrl-C stops it.\n", flush=True)
    code = watch(file, subprocess.Popen([sys.executable, *what["command"]], cwd=str(PROJECT_DIR)))
    file.with_suffix(".done").write_text(str(code), encoding="utf-8")
    print(f"\n   Ended ({EXIT_NAMES.get(code, f'code {code}')}). You can close this window, or press Enter.", flush=True)
    while True:
        try:
            input()
            return
        except EOFError:   # also what a Ctrl-C does to input() here
            if not sys.stdin or not sys.stdin.isatty():
                return


if __name__ == "__main__":
    main()
