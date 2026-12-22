"""Work that takes the model a while. The extension asks now and then how far it is."""

import queue
import secrets
import threading

from runtime import run_log
from views import ui


class Tasks:
    """One at a time, in the order they were asked for. A task: do(say) -> result, where say(text) tells what it is doing."""

    def __init__(self):
        self.all: dict[str, dict] = {}
        self.waiting: queue.Queue = queue.Queue()
        threading.Thread(target=self._work, daemon=True).start()

    def add(self, name: str, do) -> str:
        """The task's id. Asking again for something that isn't finished gives the same task."""
        for number, task in self.all.items():
            if task["name"] == name and task["state"] == "working":
                return number
        number = secrets.token_hex(8)
        self.all[number] = dict(name=name, state="working", step="Waiting for the one before it", result=None, error="")
        for old in list(self.all)[:-20]:
            if self.all[old]["state"] != "working":
                del self.all[old]
        self.waiting.put((number, do))
        return number

    def about(self, number: str) -> dict:
        task = self.all.get(number)
        if not task:
            return dict(state="failed", error="the helper was started again")
        return dict(state=task["state"], step=task["step"], error=task["error"], **(task["result"] or {}))

    def _work(self) -> None:
        while True:
            number, do = self.waiting.get()
            task = self.all[number]

            def say(text: str) -> None:
                task["step"] = text
                ui.tag("AUTOFILL", f"{text}...")

            try:
                task["result"] = do(say)
                task["state"] = "done"
            except Exception as e:   # keep going; the popup shows it
                task["error"] = f"{type(e).__name__}: {' '.join(str(e).split())[:200]}"
                task["state"] = "failed"
                run_log.log("ERROR", "autofill task", task=task["name"], error=task["error"])
                ui.tag("AUTOFILL", task["error"], "warn")
