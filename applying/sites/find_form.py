"""Getting to the application form: opening the link, pressing Apply, and finding the frame that holds the form."""

import re

from applying.sites.email_step import email_step
from applying.sites.popups import clear_popups
from applying.sites.steps import visible
from runtime import run_log

FORM_FIELDS = "input[type=file], textarea, input[type=text], input:not([type]), input[type=email], input[type=tel]"   # no type = a text box
APPLY_WORDS = re.compile(r"^\s*(apply(\s+(now|today|online|here|for\s+(this|the)\s+(job|position|role|opening)))?|start\s+(my\s+|your\s+)?application)\s*$", re.I)
BUTTON_TAGS = "a, button, [role=button]"


def apply_button(page):
    """What to press to get from a job description to its form, or None. First a button or link that says just "Apply" or
    "Apply now", then anything else that says so (some sites build buttons out of other tags, or put them in a frame), then
    a button with "Apply" somewhere in its text."""
    tries = [f.locator(BUTTON_TAGS).filter(has_text=APPLY_WORDS) for f in page.frames]
    tries += [f.get_by_text(APPLY_WORDS) for f in page.frames]   # also finds <input type=submit value="Apply now">
    tries.append(page.locator('a:has-text("Apply"), button:has-text("Apply"), [role=button]:has-text("Apply")'))
    for found in tries:
        try:
            found = found.filter(visible=True)
            if found.count():
                return found.first
        except Exception:   # a frame that went away
            continue
    return None


def press_apply(page, log_name: str) -> bool:
    """Press Apply. When that opens a new tab, its address is opened in this one, so the filler stays on one page."""
    button, tabs = apply_button(page), []

    def new_tab(tab) -> None:
        tabs.append(tab)
    page.on("popup", new_tab)
    try:
        if button is None:
            run_log.log(log_name, "no Apply button to click", url=page.url)
            return False
        run_log.log(log_name, "click", target="Apply button", url=page.url)
        button.click(timeout=3000)
        page.wait_for_timeout(1500)
        for tab in tabs[-1:]:
            tab.wait_for_load_state("domcontentloaded", timeout=15000)
            address = tab.url
            tab.close()
            if address.startswith(("http://", "https://")):
                run_log.log(log_name, "followed a new tab", url=address)
                page.goto(address, timeout=30000, wait_until="domcontentloaded")
        return True
    except Exception as e:
        run_log.log(log_name, "Apply not pressed", url=page.url, error=type(e).__name__)
        return False
    finally:
        page.remove_listener("popup", new_tab)


def find_form_frame(page, visible_only: bool = False):
    """The frame (the page itself, or an embedded iframe) with the most form fields. visible_only counts only the
    fields you can see: some sites keep every step of the form in the page, hidden."""
    best, best_n = None, 0
    for frame in page.frames:
        try:
            fields = frame.locator(FORM_FIELDS)
            n = (fields.filter(visible=True) if visible_only else fields).count()
        except Exception:
            continue
        if n > best_n:
            best, best_n = frame, n
    return best if best_n >= 3 else None


def open_standard_form(page, url: str, timeout_ms: int = 30000):
    """Greenhouse, Lever and Ashby: go to the application page and return the frame holding the form (or None)."""
    run_log.log("FORM", "open page", url=url)
    page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")
    for attempt in range(2):
        for _ in range(12):  # up to ~6 s for a script-built form to appear
            clear_popups(page)
            frame = find_form_frame(page)
            if frame:
                run_log.log("FORM", "form found", url=page.url, attempt=attempt + 1)
                return frame
            page.wait_for_timeout(500)
        if attempt == 0:  # a job description page: click its Apply button and look again
            if not press_apply(page, "FORM"):
                break
            page.wait_for_load_state("domcontentloaded")
    run_log.log("FORM", "no form found", url=page.url)
    return None


def open_generic_form(page, url, timeout_ms=30000):
    """Any other site: go to the page; if it is a job description, press Apply (up to twice) to reach a form."""
    run_log.log("GENERIC", "open page", url=url)
    page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")
    for attempt in range(3):
        for _ in range(10):  # up to ~5 s for a script-built form to appear
            clear_popups(page)
            frame = find_form_frame(page, visible_only=True)
            if frame or needs_sign_in(page):
                run_log.log("GENERIC", "form found" if frame else "sign-in page found", url=page.url, attempt=attempt + 1)
                return frame
            if email_step(page)[0] is not None:   # only your email first: the filler types it (applying/sites/email_step.py)
                run_log.log("GENERIC", "email page found", url=page.url, attempt=attempt + 1)
                return None
            page.wait_for_timeout(500)
        if not press_apply(page, "GENERIC"):
            break
    run_log.log("GENERIC", "no form found", url=page.url)
    return None


def needs_sign_in(page) -> bool:
    """A password box is showing (sign in or create account)."""
    try:
        return any(visible(f.locator("input[type=password]")) for f in page.frames)
    except Exception:
        return False
