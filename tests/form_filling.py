"""Fills made-up forms in a hidden browser and checks the result. Run it:  python -m tests.form_filling

Nothing is downloaded or sent: the forms are written here, and the model is never called.
"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

import applying.sites.standard_form as standard_form
from applying.answers.engine import Answerer

RESUME = {"name": "Jane Doe", "contact": {"email": "jane@example.com", "phone": "757-555-0123", "location": "Norfolk, VA"}}

PHONE_FORM = """
<label for=a>Email</label><input id=a>
<label for=b>Mobile Number *</label><input id=b value="+1">
<label for=c>Home phone</label><input id=c value="(___) ___-____">
<label for=d>Work phone</label><input id=d value="+1 804 555 9999">
<label for=e>Phone country code</label><input id=e value="+1">
"""


def _fill(page, html: str, resume_file: Path | None = None):
    page.set_content(html)
    with tempfile.TemporaryDirectory() as folder:
        answerer = Answerer(RESUME, {"title": "Tester", "company": "Acme"}, ask=lambda _prompt: "",
                            learned_file=Path(folder) / "learned.json", ask_unknown=False, draft_free_text=False)
        return standard_form.fill_form(page, answerer, resume_file, None)


def _check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def test_phone(page) -> None:
    report = _fill(page, PHONE_FORM)
    _check("a box holding only +1 gets the number", page.input_value("#b"), "+1 757-555-0123")
    _check("an empty mask gets the number", page.input_value("#c"), "757-555-0123")
    _check("a number that is already there is kept", page.input_value("#d"), "+1 804 555 9999")
    _check("a country code box is left alone", page.input_value("#e"), "+1")
    _check("nothing is left for you", report.attention, [])


def main() -> None:
    standard_form.review_page = lambda *args: None   # no model in these checks
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        for test in (test_phone,):
            test(page)
        browser.close()
    print("\nAll form checks passed.")


if __name__ == "__main__":
    main()
