"""Asking you a question in the terminal that nothing else could answer."""

import config.apply_settings as _cfg
from applying.answers.matching import CHOICE_KINDS, pick_option
from applying.run.notify import notify
from console.colors import paint
from console.layout import INDENT
from remote.settings import bot_running
from runtime import run_log
from runtime.ask import has_terminal, timed_input
from views import ui


def ask_user(ask, label: str, kind: str, options: list[str]) -> str | None:
    """Show one question in the terminal and read your answer with `ask` (input, or a timed one). None = you skipped it."""
    ui.show()
    ui.show(INDENT + paint("? ", "gold", True) + paint(label, "white", True) + paint("   (no answer rule)", "gray"))
    if kind in CHOICE_KINDS and options:
        for i, option in enumerate(options, 1):
            ui.show(INDENT + "  " + paint(f"{i:>2}.", "gray") + " " + option)
        reply = ask("    Number or text (Enter to skip): ").strip()
        if not reply:
            return None
        if reply.isdigit() and 1 <= int(reply) <= len(options):
            return options[int(reply) - 1]
        return pick_option(reply, options)
    reply = ask("    Your answer (Enter to skip): ").strip()
    return reply or None


def wait_for_answer(job: dict, label: str, kind: str, options: list[str]) -> str | None:
    """--full-auto: ask in the terminal like ask_user, but give up after QUESTION_WAIT_SECONDS.
    None = nobody answered (no terminal, the time ran out, a stop, or you pressed Enter to skip)."""
    seconds = float(getattr(_cfg, "QUESTION_WAIT_SECONDS", 300))
    question = " ".join(label.split())[:120]
    if seconds <= 0 or not has_terminal() or bot_running():
        run_log.log("ASK", "not asked", question=question,
                    why="no terminal" if not has_terminal() else "wait is 0" if seconds <= 0 else "the Discord bot asks you")
        return None
    notify(dict(state="question", title=job.get("title"), company=job.get("company"),
                reason=f"needs your answer within {seconds / 60:g} min: {question}"))
    run_log.log("ASK", "waiting for you", question=question, seconds=seconds)
    value = ask_user(lambda prompt: timed_input(prompt, seconds) or "", label, kind, options)
    run_log.log("ASK", "answered" if value else "no answer", question=question)
    return value
