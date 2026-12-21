"""Checks that a page which stops bots is parked as a bot check, not as "form not found". Run it:  python -m tests.bot_wall

The pages are written here; nothing is sent, no check is solved and the model is never called.
"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

import applying.sites.bot_wall as bot_wall
import applying.sites.standard_form as standard_form
from applying.answers.engine import Answerer
from applying.park_reasons import Blocked
from applying.sites.generic_site import run_application
from runtime.run_mode import set_parking
from tests.form_filling import RESUME

SITE = "https://jobs.example.test/"
FORM = "<label for=n>Full Name *</label><input id=n><label for=e>Email *</label><input type=email id=e><label for=p>Phone *</label><input type=tel id=p><button>Submit application</button>"
FRAME = "<iframe src='{}' style='width:300px;height:{}px'></iframe>"
PAGES = {
    "moment": "<title>Just a moment...</title><p>Checking your browser.</p><template id=f>" + FORM + "</template>"
              "<script>setTimeout(() => { document.title = 'Apply'; document.body.innerHTML = document.getElementById('f').innerHTML }, 1500)</script>",
    "stays": "<title>Just a moment...</title><div id=challenge-stage></div>" + FRAME.format("https://challenges.cloudflare.com/turnstile/x", 65),
    "denied": "<title>Access Denied</title><h1>Access Denied</h1><p>You don't have permission to access this server. Reference #18.2f</p>",
    "human": "<h1>One moment</h1><p>Please verify you are human to continue.</p>",
    "hold": "<p>Press &amp; Hold to confirm you are a human (and not a bot).</p><div id=px-captcha></div>",
    "captcha": "<h1>Careers</h1>" + FRAME.format("https://www.google.com/recaptcha/api2/anchor?k=1", 78),
    "plain": "<h1>Clerk</h1><p>To apply, email your resume to jobs@acme.test.</p>",
    "form": FORM + "<p>This site is protected by reCAPTCHA.</p>" + FRAME.format("https://www.google.com/recaptcha/api2/anchor?k=1", 78),
}


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def main() -> None:
    standard_form.review_page = lambda *args: None
    bot_wall.WAIT_MS = 3000
    set_parking(True)
    with sync_playwright() as p, tempfile.TemporaryDirectory() as folder:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route("**/*", lambda route: route.fulfill(body=PAGES.get(route.request.url.rsplit("/", 1)[1], ""), content_type="text/html")
                   if route.request.url.startswith(SITE) else route.fulfill(body="", content_type="text/html"))

        def run(name: str, ask=lambda _prompt: "q"):
            answerer = Answerer(RESUME, {"title": "Tester", "company": "Acme"}, learned_file=Path(folder) / "none.json", ask_unknown=False, draft_free_text=False)
            try:
                return run_application(page, SITE + name, answerer, None, None, ask=ask, show=lambda *a: None), ""
            except Blocked as blocked:
                return blocked.reason, blocked.detail

        check("a check that goes by itself: waited for, then the form is filled", (run("moment")[0], page.input_value("#e")), ("review", RESUME["contact"]["email"]))
        check("a Cloudflare check that stays: parked as a bot check, with the site", run("stays"), ("bot or human check", "jobs.example.test: a Cloudflare check"))
        for name, kind in (("denied", '"Access Denied"'), ("human", "a page that checks for bots"), ("hold", 'a "press and hold" check'), ("captcha", "a CAPTCHA")):
            check(f"parked as a bot check: {kind}", run(name), ("bot or human check", f"jobs.example.test: {kind}"))
        check("no form and no check: still form not found", run("plain")[0], "application form not found")
        check("a small CAPTCHA box in a real form doesn't count", run("form")[0], "review")
        set_parking(False)
        asked = []
        check("you are there: asked, and q stops", (run("denied", lambda prompt: asked.append(prompt) or "q")[0], "Access Denied" in asked[0]), ("stopped", True))
        browser.close()
    print("\nAll bot check page checks passed.")


if __name__ == "__main__":
    main()
