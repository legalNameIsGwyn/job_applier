"""Generic application filler for sites that have no dedicated filler (iCIMS, Taleo, SmartRecruiters,
Workable, SuccessFactors, an employer's own career page, and so on). It never clicks Submit itself (applying/submit/ does, when allowed).

It uses the same form scanner as the Greenhouse / Lever / Ashby filler, and adds what multi-page
employer sites need:

  - opens the posting and presses Apply if the form isn't on the page yet
  - where a page wants only your email address, types it and goes on (applying/sites/email_step.py)
  - if the site asks you to sign in or create an account, pauses so YOU do it in the browser window
    (the login is kept in the saved browser profile; the code never sees a password)
  - fills every field it has an answer for, then either clicks Next / Continue (GENERIC_AUTO_ADVANCE,
    only when nothing on the page needs you) or waits while you fix the page
  - stops when it reaches a page whose only forward button is Submit / Finish / Review

Generic means "best effort": custom sites vary a lot. Anything it can't do is left for you, and the
form stays open in the browser.
"""

import re
from urllib.parse import urlsplit

from applying.park_reasons import can_help, NO_FORM, SIGN_IN, stop_for_questions, stop_or_ask
from applying.run.notify import ping
from applying.sites.bot_wall import stop_at_wall
from applying.sites.carry_on import pick_button
from applying.sites.email_step import pass_email_step
from applying.sites.find_form import find_form_frame, needs_sign_in, open_generic_form
from applying.sites.form_scan_js import SCAN_JS
from applying.sites.popups import clear_popups, popup_note
from applying.sites.standard_form import fill_form
from applying.sites.steps import body_text, park_or_stop_here, pause_reason, run_and_log
from runtime import run_log
from still_open.closed_text import closed_in_text
from views import ui

# Buttons that move forward without sending anything.
NEXT_RE = re.compile(
    r"^\s*(save\s*(and|&)\s*(continue|next)|next(\s+(step|page))?|continue(\s+(application|to\s+\w+))?|proceed|"
    r"go to next step|start application)\s*[>»→]?\s*$", re.IGNORECASE)

# Buttons that send or finalize. These are never clicked.
FINAL_RE = re.compile(r"submit|send application|finish|complete application|confirm|place|agree|accept|apply now|review",
                      re.IGNORECASE)
BUTTONS = "button, input[type=submit], input[type=button], a[role=button], [role=button]"


def _button_text(button) -> str:
    try:
        text = button.inner_text(timeout=1000)
        return " ".join((text or button.get_attribute("value") or "").split())
    except Exception:
        return ""


def forward_buttons(page) -> tuple[object | None, bool]:
    """(the Next / Continue button or None, whether a final Submit-like button is showing)."""
    next_button, final = None, False
    for frame in page.frames:
        try:
            buttons = frame.locator(BUTTONS).filter(visible=True)
            count = min(buttons.count(), 40)
        except Exception:
            continue
        for i in range(count):
            button = buttons.nth(i)
            text = _button_text(button)
            if not text:
                continue
            if NEXT_RE.match(text) and next_button is None:
                next_button = button
            elif FINAL_RE.search(text) and not NEXT_RE.match(text):
                final = True
    return next_button, final


def _signature(page, frame) -> str:
    """Identifies the current page, to notice when clicking Next didn't change anything."""
    try:
        labels = [f["label"] for f in frame.evaluate(SCAN_JS)]
    except Exception:
        labels = []
    return page.url + "|" + "|".join(labels)


def _run_application(page, link, answerer, resume_file, letter_file, ask=ui.ask, show=ui.show, show_report=None,
                     auto_advance=True, max_steps=10, timeout_ms=30000, carry_on=False) -> str:
    """Fill the application. Returns "review" (ready for you), "closed", "noform" or "stopped". carry_on=True starts from
    the page that is showing instead of opening the link (applying/sites/carry_on.py)."""
    frame = None if carry_on else open_generic_form(page, link, timeout_ms)
    body = body_text(page)
    if not carry_on and frame is None and not needs_sign_in(page) and closed_in_text(body):
        show("  This posting says it is closed.")
        return "closed"

    last_signature, stuck = None, 0
    for step in range(1, max_steps + 1):
        page.wait_for_timeout(1500)
        clear_popups(page, ask)
        if find_form_frame(page, visible_only=True) is None and pass_email_step(page, answerer.values.get("email", ""), ask):
            clear_popups(page, ask)

        if needs_sign_in(page):
            reply = stop_or_ask(SIGN_IN, "\n  This site wants you to sign in or create an account. Do that in the "
                                f"browser window (first time only):\n    {page.url.split('?')[0]}\n  then press Enter here (q = stop): ", ask,
                                detail=urlsplit(page.url).netloc)
            if reply.strip().lower().startswith("q"):
                return "stopped"
            page.wait_for_timeout(2500)
            if needs_sign_in(page):
                show("  Still on the sign-in page; stopping. Run again after you are signed in.")
                return "stopped"
            frame = find_form_frame(page, visible_only=True)

        frame = find_form_frame(page, visible_only=True) or frame
        if frame is None:
            wall = stop_at_wall(page, ask)   # a bot check instead of a form: parked as one, not as "form not found"
            if wall == "stop":
                return "stopped"
            if wall:
                frame = find_form_frame(page, visible_only=True)
        if frame is None:
            reply = stop_or_ask(NO_FORM, "  I can't find a form on this page. Get to the application form in the "
                                "browser, then press Enter (q = stop): ", ask, detail=urlsplit(page.url).netloc + popup_note(page))
            if reply.strip().lower().startswith("q"):
                return "noform"
            frame = find_form_frame(page, visible_only=True)
            if frame is None:
                return "noform"

        signature = _signature(page, frame)
        stuck = stuck + 1 if signature == last_signature else 0
        last_signature = signature

        run_log.log("GENERIC", "page", step=step, url=page.url, same_as_last=bool(stuck))
        show(f"\n  --- Page {step} of the application ---")
        while True:
            report = fill_form(frame, answerer, resume_file, letter_file)
            run_log.log("GENERIC", "page filled", step=step, filled=len(report.filled), needs_you=len(report.attention))
            if show_report:
                show_report(report)
            if not stop_for_questions(report, answerer):
                break
            frame = find_form_frame(page, visible_only=True) or frame   # you answered: the same page once more

        clear_popups(page, ask)
        next_button, final = forward_buttons(page)
        run_log.log("GENERIC", "buttons", next=next_button is not None, final=final)
        chosen = False   # you picked the button yourself, so there is nothing to pause for
        if next_button is None and carry_on and not can_help() and (step == 1 or not final):   # on Discord you pick the Submit button there
            picked = pick_button(page, ask, BUTTONS, _button_text, lambda text: bool(FINAL_RE.search(text)))
            if picked == "moved":
                continue
            next_button, chosen = picked, picked is not None
        if next_button is None:
            if final:
                show("  Reached the last page (only Submit / Review is left). Check everything, then send it yourself.")
            else:
                show("  No Next button found. The rest is for you.")
            return "review"

        if not chosen and (report.attention or not auto_advance or stuck):
            if park_or_stop_here(report, stuck, f"page {step}", show):
                return "review"
            why = pause_reason(report, stuck)
            ping()   # the run is paused until you press Enter
            reply = ask(f"  Pausing ({why}). Fix this page in the browser, then press Enter to go on "
                        "(q = stop here, n = I moved on myself): ")
            answer = reply.strip().lower()
            if answer.startswith("q"):
                return "stopped"
            if answer.startswith("n"):
                continue
            next_button, final = forward_buttons(page)
            if next_button is None:
                return "review"
        try:
            run_log.log("GENERIC", "click", target="Next button", text=_button_text(next_button), step=step)
            next_button.click(timeout=5000)
        except Exception as e:
            run_log.log("GENERIC", "Next button not clicked", step=step, error=type(e).__name__)
            show(f"  Couldn't press Next ({type(e).__name__}). Go on yourself.")
            return "stopped"
        page.wait_for_timeout(2500)
    show("  Stopped after the maximum number of pages (GENERIC_MAX_STEPS).")
    return "stopped"


def run_application(page, link, *args, **kwargs) -> str:
    """Fill the application (_run_application), with the start and the outcome in the run log."""
    return run_and_log("GENERIC", _run_application, page, link, *args, **kwargs)
