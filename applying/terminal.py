"""What an apply run prints and asks: colors for filled answers, the questions, the result lines and the header."""

import re

from runtime.run_mode import full_auto
from runtime import run_log
from console.colors import paint
from console.layout import INDENT, wrap
from scoring.resume_loader import load_resume
from llm.ollama_client import MODEL
from db.active_profile import active_profile_name
from views import ui

# Color of where a filled answer came from; the same words are written to fill_report.txt.
SOURCE_COLORS = {"rule": "green", "learned": "sky", "draft": "orange", "asked": "gold",
                 "blank": "gray", "never": "red", "unknown": "red", "ticked": "mint", "other": "yellow"}
RESULT_KINDS = {"applied": "ok", "filled": "ok", "skipped": "skip", "closed": "bad", "opened": "warn",
                "held": "warn", "submitting": "warn", "submitted-unverified": "warn"}
CLOSED_TEXT = "The page text says this posting is closed. Not recording it as closed; check it in the browser."


def warn(text: str) -> None:
    ui.tag("APPLY", text, "warn")


def show_line(text: str) -> None:
    """The Workday and generic fillers report progress as plain lines; print them in the console style."""
    body = text.strip()
    if text.startswith("\n"):
        ui.show()
    if not body:
        return

    run_log.log("FILL", "progress", text=body)
    heading = re.match(r"-+\s*(.*?)\s*-+$", body)
    
    if heading:
        ui.heading(heading.group(1))
    elif body.lower().startswith("reached"):
        ui.decision("ok", body)
    elif re.search(r"closed|stopping|stopped|couldn.t|can.t find|still on|errors?\b|failed|could not|maximum", body, re.I):
        warn(body)
    else:
        ui.show(wrap(body, color="white"))


def style_prompt(prompt: str) -> str:
    """A question for you, in color: a gold arrow and gold text. The space before the cursor is kept."""
    lead = "\n" * (len(prompt) - len(prompt.lstrip("\n")))
    lines = prompt.strip("\n").split("\n")
    out = []
    for i, line in enumerate(lines):
        space = " " if i == len(lines) - 1 and line.endswith(" ") else ""
        out.append(INDENT + (paint("▶ ", "gold", True) if i == 0 else "  ") + paint(line.strip(), "gold") + space)
    return lead + "\n".join(out)


def ask_you(prompt: str = "") -> str:
    if full_auto():   # nobody to ask: "q" means "stop here" to every question that can still get this far
        run_log.log("ASK", "unattended: answered q", prompt=" ".join(prompt.split()))
        return "q"
    return ui.ask(style_prompt(prompt))


def show_result(status: str) -> None:
    ui.decision(RESULT_KINDS.get(status, "skip"), f"{status}: recorded")


def print_report(report) -> None:

    if report.uploaded:
        run_log.log("FILL", "upload", files=", ".join(report.uploaded))
    for label, value, source in report.filled:
        run_log.log("FILL", label, source=source, value=value)
    for label, why in report.attention:
        run_log.log("ATTENTION", label, why=why)
    for label, why in report.doubts:
        run_log.log("REMARK", label, why=why)

    if report.uploaded:
        ui.say("upload", ", ".join(report.uploaded), color="mint")
    for label, value, source in report.filled:
        text = " ".join(str(value).split())
        text = text if len(text) <= 160 else text[:159] + "…"    # the full text is in fill_report.txt
        first = INDENT + paint(source.ljust(7), SOURCE_COLORS.get(source, "white"), True) + " " \
            + paint(f"{label[:30]:<30}", "gray") + " "
        ui.show(wrap(text, first, INDENT + " " * (7 + 1 + 30 + 1), color="white") if text
                else first + paint("(left blank)", "gray"))
    if report.attention:
        ui.heading("NEEDS YOUR ATTENTION")
        for label, why in report.attention:
            ui.decision("warn", f"{label[:60]}: {why}")
    if report.doubts:
        ui.heading("REMARKS (they don't stop the form)")
        for label, why in report.doubts:
            ui.decision("skip", f"{label[:60]}: {why}")


def show_banner(mode: str, min_score) -> None:
    """The same header find.py prints, so you can see which profile this run loaded."""
    from datetime import datetime
    ui.banner(active_profile_name(), mode, MODEL, load_resume().get("name", "unknown"), min_score,
              datetime.now().strftime("%a %Y-%m-%d %H:%M"), score_label="apply")
