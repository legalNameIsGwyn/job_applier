"""Checks remote/window.py with real programs, in hidden windows: exit codes, Ctrl-C from Discord's Stop, and a program that won't stop.
Run it:  python -m tests.remote_window
"""

import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import remote.window as window

SCRIPTS = {
    "ends": ("print('hello')", False, 0),
    "fails": ("raise SystemExit(2)", False, 2),
    "stops": ("import time\ntry:\n    time.sleep(60)\nexcept KeyboardInterrupt:\n    raise SystemExit(3)", True, 3),
    "stubborn": ("import signal, time\nsignal.signal(signal.SIGINT, lambda *a: None)\nend = time.time() + 90\nwhile time.time() < end: time.sleep(0.2)", True, None),
}


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def one(name: str):
    code, stop, _wanted = SCRIPTS[name]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        script = Path(folder) / "program.py"
        script.write_text(code, encoding="utf-8")
        w = window.open_window(name, [str(script)])
        try:
            if stop:
                time.sleep(4)
                assert w.poll() is None, f"{name} ended too early"
                w.stop()
            end = time.time() + 50
            while w.poll() is None and time.time() < end:
                time.sleep(0.1)
            time.sleep(0.5)
            return w.returncode, w.process.poll() is None   # the window itself stays open, so you can read it
        finally:
            w.process.kill()


def main() -> None:
    window.subprocess.CREATE_NEW_CONSOLE = subprocess.CREATE_NO_WINDOW   # a real console, but you don't see it
    with ThreadPoolExecutor() as pool:
        results = dict(zip(SCRIPTS, pool.map(one, SCRIPTS)))
    for name, (_code, _stop, wanted) in SCRIPTS.items():
        code, still_open = results[name]
        if wanted is None:
            check(f"{name}: ended the hard way", (code is not None and code != 0, still_open), (True, True))
        else:
            check(f"{name}: its exit code arrives, and the window stays open", (code, still_open), (wanted, True))
    print("\nAll window checks passed.")


if __name__ == "__main__":
    main()
