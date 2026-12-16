"""Getting to the application form: opening the link, pressing Apply, and finding the frame that holds the form."""

from applying.sites.popups import clear_popups
from applying.sites.steps import visible
from runtime import run_log

FORM_FIELDS = "input[type=file], textarea, input[type=text], input[type=email], input[type=tel]"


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
            button = page.locator('a:has-text("Apply"), button:has-text("Apply")').filter(visible=True).first
            try:
                run_log.log("FORM", "click", target="Apply button", url=page.url)
                button.click(timeout=3000)
            except Exception as e:
                run_log.log("FORM", "no Apply button to click", url=page.url, error=type(e).__name__)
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
            page.wait_for_timeout(500)
        button = page.locator('a:has-text("Apply"), button:has-text("Apply"), [role=button]:has-text("Apply")') \
            .filter(visible=True).first
        try:
            run_log.log("GENERIC", "click", target="Apply button", url=page.url)
            button.click(timeout=3000)
        except Exception as e:
            run_log.log("GENERIC", "no Apply button to click", url=page.url, error=type(e).__name__)
            break
        page.wait_for_timeout(1500)
    run_log.log("GENERIC", "no form found", url=page.url)
    return None


def needs_sign_in(page) -> bool:
    """A password box is showing (sign in or create account)."""
    try:
        return any(visible(f.locator("input[type=password]")) for f in page.frames)
    except Exception:
        return False
