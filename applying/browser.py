"""The saved browser profile: opening it, and signing in to a site by hand."""

import config.apply_settings as _cfg
from runtime.run_mode import full_auto
from applying.run.notify import ping
from config.apply_settings import BROWSER_PROFILE_DIR, HEADLESS, SLOW_MO_MS
from runtime import run_log
from console.lines import tag

BROWSER = getattr(_cfg, "BROWSER", "chromium")

# Chromium keeps a minimized or covered window running at full speed with these (otherwise it may pause timers and
# redraws, and the fillers wait for a page that never finishes).
MINIMIZED_ARGS = ["--start-minimized", "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
                  "--disable-background-timer-throttling"]


def open_profile(playwright, profile_dir=None):
    """Open the saved browser profile. In a --full-auto run the window starts minimized (BROWSER_MINIMIZED, chromium only)."""
    minimized = bool(getattr(_cfg, "BROWSER_MINIMIZED", True)) and full_auto() and BROWSER == "chromium" and not HEADLESS
    run_log.log("BROWSER", "open", browser=BROWSER, profile=str(profile_dir or BROWSER_PROFILE_DIR), headless=HEADLESS,
               minimized=minimized)
    return getattr(playwright, BROWSER).launch_persistent_context(
        str(profile_dir or BROWSER_PROFILE_DIR), headless=HEADLESS, slow_mo=SLOW_MO_MS, no_viewport=True,
        args=MINIMIZED_ARGS if minimized else [])


def login(site: str = "linkedin") -> None:
    """Open the saved browser profile on a sign-in page so you can log in by hand, once."""
    from playwright.sync_api import sync_playwright
    url = {"linkedin": "https://www.linkedin.com/login", "indeed": "https://secure.indeed.com/auth"}[site]
    with sync_playwright() as p:
        context = open_profile(p)
        try:
            page = context.new_page()
            page.goto(url)
            ping()   # waiting for you to sign in
            input(f"Log in to {site} in the browser window (including any verification), then press Enter here: ")
        finally:
            context.close()
    tag("APPLY", "Saved. Your login is remembered in the browser profile folder.")
