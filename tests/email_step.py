"""Checks the page that asks only for your email before the form. Run it:  python -m tests.email_step

The pages are written here; nothing is sent and the model is never called.
"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

import applying.sites.standard_form as standard_form
from applying.answers.engine import Answerer
from applying.park_reasons import Blocked
from applying.sites.email_step import email_step
from applying.sites.generic_site import run_application
from runtime.run_mode import set_parking
from tests.form_filling import RESUME

SITE = "https://jobs.example.test/"
FORM = "<label for=n>Full Name *</label><input id=n><label for=e>Email *</label><input type=email id=e><label for=p>Phone *</label><input type=tel id=p><button>Submit application</button>"


def gate(after: str, button: str = "<button type=button onclick=go()>Continue</button>", extra: str = "") -> str:
    return f"""<div id=app><h2>Let's start</h2><label for=m>Email address *</label><input id=m type=email>{extra}{button}</div>
        <template id=next>{after}</template><script>function go() {{ window.typed = m.value; setTimeout(() => app.innerHTML = document.getElementById('next').innerHTML, 700) }}</script>"""


ALERTS = "<h2>Get job alerts</h2><label for=m>Email</label><input id=m type=email><button>Submit</button>"
PAGES = {
    "form": gate(FORM), "password": gate("<p>Welcome back</p><input type=password id=pw><button>Sign in</button>"),
    "code": gate("<p>Enter the security code we emailed you</p><input id=c>"),
    "stays": gate("", "<button type=button onclick='window.pressed = (window.pressed || 0) + 1'>Next</button>"),
    "terms": gate(FORM, extra="<input type=checkbox id=t required><label for=t>I agree to the terms</label>"),
    "account": gate(FORM, "<button type=button onclick=go()>Create account</button>"),
    "job": "<h1>Clerk</h1><p>A job.</p><a href='/form'>Apply now</a><div>" + ALERTS + "</div>",
}


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def main() -> None:
    standard_form.review_page = lambda *args: None
    set_parking(True)
    with sync_playwright() as p, tempfile.TemporaryDirectory() as folder:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route(SITE + "**", lambda route: route.fulfill(body=PAGES[route.request.url.rsplit("/", 1)[1]], content_type="text/html"))
        email = RESUME["contact"]["email"]

        def run(name: str) -> str:
            answerer = Answerer(RESUME, {"title": "Tester", "company": "Acme"}, learned_file=Path(folder) / "none.json", ask_unknown=False, draft_free_text=False)
            try:
                return run_application(page, SITE + name, answerer, None, None, ask=lambda _prompt: "q", show=lambda *a: None)
            except Blocked as blocked:
                return blocked.reason
        check("only the email: typed, then the form is filled", (run("form"), page.evaluate("window.typed"), page.input_value("#e")), ("review", email, email))
        check("a password comes next: the job needs a sign-in", (run("password"), page.evaluate("window.typed"), page.input_value("#pw")), ("sign-in needed", email, ""))
        check("a code comes next: that is yours", (run("code"), page.input_value("#c")), ("security code needed to finish", ""))
        check("the page stays: pressed once, then it stops", (run("stays"), page.evaluate("window.pressed")), ("application form not found", 1))
        check("terms to agree to: the email is there, nothing is ticked or pressed", (run("terms"), page.input_value("#m"), page.is_checked("#t"), page.evaluate("window.typed")), ("application form not found", email, False, None))
        check("no account is made", (run("account"), page.input_value("#m"), page.evaluate("window.typed")), ("application form not found", email, None))
        check("a box for job alerts is left alone, and Apply is pressed", (run("job"), page.evaluate("window.typed")), ("review", email))
        for label, html in (("job alerts", ALERTS), ("a search box", "<input type=search aria-label='Search email jobs'><button>Go</button>"), ("an email box in a longer form", FORM), ("a sign-in box", "<input type=email><input type=password><button>Sign in</button>")):
            page.goto("about:blank")
            page.set_content(html)
            check(f"not an email page: {label}", email_step(page), (None, ""))
        browser.close()
    print("\nAll email page checks passed.")


if __name__ == "__main__":
    main()
