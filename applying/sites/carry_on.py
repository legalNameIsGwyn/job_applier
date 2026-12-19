"""Filling again from the page you are on, when you answer r at the last question of an application.

The page is not opened again, so nothing already typed is lost: boxes that hold an answer are left as they are. If the
program doesn't recognise the button that goes to the next page, it shows you the buttons and you pick one.
"""

import re
from contextlib import nullcontext

from applying.run.notify import ping
from applying.sites.popup_list import NEVER_PRESS
from console.colors import paint
from console.layout import INDENT
from runtime import run_log
from runtime.run_mode import asking_you
from views import ui

AGAIN = "again"   # the answer r, as the final questions return it
MOST_SHOWN = 12
GOES_ON = re.compile(r"continue|next|proceed|forward|save", re.I)


def wants_again(reply: str) -> bool:
    return reply.strip().lower().startswith("r")


def keep_filling(page, ats: str, answerer, resume_file, letter_file, ask, show, show_report, settings: dict,
                 here: bool = True) -> str:
    """Fill from the page that is showing. Returns the filler's outcome ("review", "stopped" or "noform"). You are here,
    so it asks instead of parking the job (here=False: you are on Discord, so a question still parks it)."""
    run_log.log("APPLY", "filling again from this page", ats=ats, url=page.url)
    if ats == "workday":
        from applying.sites.workday import run_application
        options = {"auto_advance": settings["workday_auto_advance"], "max_steps": settings["workday_max_steps"]}
    else:
        from applying.sites.generic_site import run_application
        options = {"auto_advance": settings["auto_advance"], "max_steps": settings["max_steps"]}
    with asking_you() if here else nullcontext():
        return run_application(page, page.url, answerer, resume_file, letter_file, ask=ask, show=show,
                               show_report=show_report, carry_on=True, **options)


def pick_button(page, ask, buttons_selector: str, text_of, is_final):
    """Show the page's buttons and let you choose the one that goes on. Returns the button, "moved" when you went on
    yourself, or None to stop. Buttons that send the application are not offered."""
    found = []
    for frame in page.frames:
        try:
            buttons = frame.locator(buttons_selector + ", a").filter(visible=True)
            for i in range(min(buttons.count(), 150)):
                button = buttons.nth(i)
                text = text_of(button)
                is_link = button.evaluate("e => e.tagName === 'A' && e.getAttribute('role') !== 'button'")
                if (text and len(text) <= 40 and not is_final(text) and not NEVER_PRESS.search(text)
                        and (GOES_ON.search(text) or not is_link) and text not in [t for t, _b in found]):
                    found.append((text, button))
        except Exception:
            continue
    found.sort(key=lambda item: not GOES_ON.search(item[0]))   # the likely ones first
    found = found[:MOST_SHOWN]
    ui.show()
    ui.show(INDENT + paint("? ", "gold", True) + paint("Which button goes to the next page?", "white", True))
    for number, (text, _button) in enumerate(found, 1):
        ui.show(INDENT + "  " + paint(f"{number:>2}.", "gray") + " " + text)
    ping()
    reply = ask("  Number of the button, or press it yourself in the browser and then press Enter (q = there is none): ").strip().lower()
    if reply.startswith("q"):
        return None
    if not reply.isdigit() or not 1 <= int(reply) <= len(found):
        return "moved"
    text, button = found[int(reply) - 1]
    if text_of(button) != text:   # the page changed while you were choosing
        ui.note("The page changed, so nothing was pressed.")
        return "moved"
    return button
