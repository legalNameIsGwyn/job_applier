"""Workday application wizard: fills each page and stops at the Review page. It never submits itself.

Workday applications are a sequence of pages (My Information, My Experience, Application Questions,
Voluntary Disclosures, Self Identify, Review) and need an account for each employer. The first time you
apply to an employer, the tool pauses so YOU sign in or create the account in the browser window; the
login is kept in the saved browser profile, so later applications to that employer need nothing.
The tool never sees or stores a password.

Per page it fills what it can, then either clicks "Save and Continue" (WORKDAY_AUTO_ADVANCE, only when
nothing on the page needs you) or waits while you fix the page. The final "Submit" is left to you
or to applying/submit/.
"""

import re
from urllib.parse import urlsplit, urlunsplit

from applying.park_reasons import NO_APPLY_BUTTON, NO_CONTINUE, PAGE_ERRORS, SIGN_IN, stop_for_questions, stop_or_ask
from applying.sites.steps import body_text, park_or_stop_here, pause_reason, run_and_log, visible
from applying.sites.popups import clear_popups
from applying.sites.standard_form import fill_form
from runtime import run_log
from still_open.closed_text import closed_in_text
from views import ui

NEXT_BUTTONS = ('[data-automation-id="pageFooterNextButton"], '
                '[data-automation-id="bottom-navigation-next-button"]')


def _step_title(page) -> str:
    for selector in ('[data-automation-id="progressBarActiveStep"]', "h2", "h1"):
        loc = page.locator(selector).filter(visible=True)
        try:
            if loc.count():
                return " ".join(loc.first.inner_text(timeout=2000).split())[:80]
        except Exception:
            continue
    return ""


SIGN_IN_STEP = re.compile(r"sign ?in|create account|log ?in", re.I)   # step titles such as "Create Account/Sign In"


def _needs_sign_in(page) -> bool:
    """True on a login URL, a password box, or the wizard's own "Create Account/Sign In" step (the sign-in options
    page has no password box yet)."""
    return (visible(page.locator("input[type=password]")) or bool(re.search(r"/login|/signin", page.url, re.I))
            or bool(SIGN_IN_STEP.search(_step_title(page))))


def _next_button(page):
    """The page's Save-and-Continue button, or None. A button that says Submit is never returned."""
    candidates = [page.locator(NEXT_BUTTONS).filter(visible=True).first,
                  page.get_by_role("button", name=re.compile(r"^(save and continue|next|continue)$", re.I)).filter(visible=True).first]
    for button in candidates:
        try:
            if button.count() and not re.search(r"submit", button.inner_text(timeout=2000), re.I):
                return button
        except Exception:
            continue
    return None


def _at_review(page) -> bool:
    submit = page.get_by_role("button", name=re.compile(r"submit", re.I)).filter(visible=True)
    return visible(submit) or bool(re.search(r"review", _step_title(page), re.I))


APPLY_WORD = re.compile(r"^\s*apply\b", re.I)
# Things that start with or sit near "apply" but aren't the posting's Apply button (cookie / privacy banners,
# "Apply Manually" which is the next step, "Apply with LinkedIn", "Application status").
NOT_THE_APPLY_BUTTON = re.compile(r"accept|cookie|privacy|consent|reject|decline|preference|manual|"
                                  r"with (linkedin|google|indeed)|status", re.I)
OTHER_TAGS = 'a, button, [role="button"], [role="link"], div[tabindex], span[tabindex]'


def _find_apply_button(page, wait_ms: int = 15000):
    """The posting's Apply control, or None. Workday draws it late, and it may be a link, a button or another tag."""
    main = page.locator('[data-automation-id="adventureButton"]').filter(visible=True)
    try:
        main.first.wait_for(state="visible", timeout=wait_ms)
        return main.first
    except Exception:
        pass
    pool = (page.get_by_role("button", name=APPLY_WORD)
            .or_(page.get_by_role("link", name=APPLY_WORD))
            .or_(page.locator(OTHER_TAGS).filter(has_text=APPLY_WORD)))
    try:
        found = pool.count()
    except Exception:
        return None
    for i in range(min(found, 25)):
        item = pool.nth(i)
        try:
            if not item.is_visible():
                continue
            label = (item.inner_text(timeout=1000) or item.get_attribute("aria-label")
                     or item.get_attribute("value") or "").strip()
        except Exception:
            continue
        if label and len(label) <= 40 and APPLY_WORD.match(label) and not NOT_THE_APPLY_BUTTON.search(label):
            return item
    return None


def _in_application_already(page) -> bool:
    """True if the page is already past the posting (autofill / apply-manually choice, or sign-in)."""
    choice = page.locator('[data-automation-id="autofillWithResume"], [data-automation-id="applyManually"]')
    return visible(choice) or _needs_sign_in(page)


def _start_application(page, resume_file, ask) -> None:
    """From the job posting, press Apply and choose to autofill from the resume (or apply manually)."""
    apply = _find_apply_button(page)
    run_log.log("WORKDAY", "apply button", found=apply is not None, url=page.url)
    if apply is not None:
        run_log.log("WORKDAY", "click", target="Apply button")
        apply.click(timeout=5000)
        page.wait_for_timeout(2500)
    elif not _in_application_already(page):
        # No Apply control found: Workday's own Apply link is the posting address + /apply, so go there directly.
        parts = urlsplit(page.url)
        path = parts.path.rstrip("/")
        if not path.endswith("/apply"):
            ui.tag("WORKDAY", "Couldn't find the Apply button; opening the posting's /apply address instead.")
            try:
                page.goto(urlunsplit((parts.scheme, parts.netloc, path + "/apply", parts.query, "")),
                          timeout=45000, wait_until="domcontentloaded")
                page.wait_for_timeout(3000)
            except Exception as e:
                ui.tag("WORKDAY", f"Could not open it: {type(e).__name__}", "warn")
        if not _in_application_already(page):
            stop_or_ask(NO_APPLY_BUTTON, "\n  Still no Apply button. Click Apply yourself in the browser window "
                        "(leave the page on the sign-in or autofill step), then press Enter here: ", ask,
                        detail=urlsplit(page.url).netloc)

    autofill = page.locator('[data-automation-id="autofillWithResume"]').or_(
        page.get_by_text(re.compile(r"autofill with resume", re.I))).filter(visible=True)
    if visible(autofill) and resume_file and resume_file.exists():
        run_log.log("WORKDAY", "click", target="Autofill with Resume")
        autofill.first.click(timeout=5000)
        page.wait_for_timeout(1500)
        try:
            run_log.log("WORKDAY", "upload", file=resume_file.name)
            page.locator("input[type=file]").first.set_input_files(str(resume_file), timeout=8000)
            page.wait_for_timeout(5000)  # Workday reads the resume
            cont = page.get_by_role("button", name=re.compile(r"^continue$", re.I)).or_(
                page.locator('[data-automation-id="pageFooterNextButton"]')).filter(visible=True)
            if visible(cont):
                run_log.log("WORKDAY", "click", target="Continue after autofill")
                cont.first.click(timeout=5000)
        except Exception as e:
            ui.tag("WORKDAY", f"Could not use Autofill with Resume: {type(e).__name__}; continuing manually", "warn")
        return
    manual = page.locator('[data-automation-id="applyManually"]').or_(
        page.get_by_text(re.compile(r"apply manually", re.I))).filter(visible=True)
    if visible(manual):
        run_log.log("WORKDAY", "click", target="Apply Manually")
        manual.first.click(timeout=5000)


def _run_application(page, link, answerer, resume_file, letter_file, ask=ui.ask, show=ui.show, show_report=None,
                     auto_advance=True, max_steps=12, carry_on=False) -> str:
    """Walk the Workday wizard. Returns "review" (ready for you), "closed" or "stopped". carry_on=True starts from the
    page that is showing instead of opening the link (applying/sites/carry_on.py)."""
    if not carry_on:
        run_log.log("WORKDAY", "open page", url=link)
        page.goto(link, timeout=45000, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        clear_popups(page, ask)
        if closed_in_text(body_text(page)) and not visible(page.locator('[data-automation-id="adventureButton"]')):
            show("  This Workday posting says it is closed.")
            return "closed"
    if not carry_on or visible(page.locator('[data-automation-id="adventureButton"], [data-automation-id="applyManually"]')):
        _start_application(page, resume_file, ask)
    last_title, repeats = None, 0
    for _ in range(max_steps):
        page.wait_for_timeout(2000)
        clear_popups(page, ask)
        if _needs_sign_in(page):
            stop_or_ask(SIGN_IN, "\n  Sign in or create your account for this employer in the browser window "
                        f"(first time only):\n    {page.url.split('?')[0]}\n  then press Enter here: ", ask, detail=urlsplit(page.url).netloc)
            page.wait_for_timeout(2000)
            if _needs_sign_in(page):
                show("  Still on the sign-in page; stopping. Run again after you are signed in.")
                return "stopped"
            continue

        title = _step_title(page)
        repeats = repeats + 1 if title == last_title else 0
        last_title = title
        run_log.log("WORKDAY", "page", title=title or "(untitled)", url=page.url, same_as_last=bool(repeats))
        show(f"\n  --- Workday page: {title or '(untitled)'} ---")

        while True:
            report = fill_form(page, answerer, resume_file, letter_file)
            run_log.log("WORKDAY", "page filled", title=title or "(untitled)", filled=len(report.filled), needs_you=len(report.attention))
            if show_report:
                show_report(report)
            if not stop_for_questions(report, answerer):   # you answered: the same page once more
                break

        if _at_review(page):
            show("  Reached the Review page. Check everything, then submit it yourself.")
            return "review"

        button = _next_button(page)
        if button is None:
            reply = stop_or_ask(NO_CONTINUE, "  I can't find the Continue button here. Move to the next page yourself, "
                                "then press Enter (q = stop): ", ask, detail=title)
            if reply.strip().lower().startswith("q"):
                return "stopped"
            continue

        stuck = repeats >= 1
        if report.attention or not auto_advance or stuck:
            if park_or_stop_here(report, stuck, title, show):
                return "review"
            why = pause_reason(report, stuck)
            reply = ask(f"  Pausing ({why}). Fix this page in the browser, then press Enter to continue "
                        "(q = stop here): ")
            if reply.strip().lower().startswith("q"):
                return "stopped"
            if _at_review(page):
                continue
            button = _next_button(page)
            if button is None:
                continue
        run_log.log("WORKDAY", "click", target="Save and Continue", page=title or "(untitled)")
        button.click(timeout=5000)
        page.wait_for_timeout(2500)
        if visible(page.locator('[data-automation-id="errorBanner"]')) or re.search(
                r"errors? found", body_text(page), re.I):
            run_log.log("WORKDAY", "the site reports errors", page=title or "(untitled)")
            reply = stop_or_ask(PAGE_ERRORS, "  Workday reports errors on that page. Fix them in the browser, then "
                                "press Enter (q = stop here): ", ask, detail=title)
            if reply.strip().lower().startswith("q"):
                return "stopped"
    show("  Stopped after the maximum number of pages (WORKDAY_MAX_STEPS).")
    return "stopped"


def run_application(page, link, *args, **kwargs) -> str:
    """Fill the application (_run_application), with the start and the outcome in the run log."""
    return run_and_log("WORKDAY", _run_application, page, link, *args, **kwargs)
