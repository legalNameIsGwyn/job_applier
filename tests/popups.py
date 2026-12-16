"""Shows made-up popups in a hidden browser and checks what is pressed. Run it:  python -m tests.popups"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from applying.sites import popup_list, popups
from applying.sites.find_form import open_generic_form
from runtime.run_mode import set_parking

FORM = "<label>First name<input type=text></label><label>Last name<input type=text></label><label>Email<input type=email></label>"
PRIVACY = "Certain jurisdictions require notice of how we use your personal information."


def _page(text: str, buttons: list[str], extra: str = "", style: str = "top:30%;left:25%;width:50%;height:40%") -> str:
    made = "".join(f"<button onclick=\"pressed.push('{b}');this.closest('.pop').remove()\">{b}</button>" for b in buttons)
    return f"<script>var pressed = []</script>{FORM}<div class=pop style='position:fixed;z-index:9;background:#fff;{style}'><p>{text}</p>{extra}{made}</div>"


def _check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def main() -> None:
    served = {"html": ""}
    asked = []

    def ask_with(*replies):
        waiting = list(replies)
        asked.clear()
        return lambda prompt: (asked.append(prompt), waiting.pop(0))[1]

    def show(html: str, site: str = "jobs.example.test"):
        served["html"] = html
        page.goto(f"https://{site}/job")

    def pressed() -> list:
        return page.evaluate("pressed")

    def must_not_ask(prompt):
        raise AssertionError(f"asked: {prompt}")

    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        popup_list.POPUPS_FILE = Path(folder) / "popups.json"
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route("**/*", lambda route: route.fulfill(body=served["html"], content_type="text/html"))
        set_parking(False)
        privacy = _page(PRIVACY, ["Consent and Continue", "Decline and Close"])

        show(privacy)
        popups.clear_popups(page, ask_with("2", "n"))
        _check("an unknown popup: the button you pick is pressed", pressed(), ["Decline and Close"])
        _check("nothing is remembered when you say no", popup_list.load(), [])

        show(privacy)
        popups.clear_popups(page, ask_with("1", "y"))
        _check("your choice is pressed and remembered", (pressed(), len(popup_list.load())), (["Consent and Continue"], 1))
        show(privacy)
        popups.clear_popups(page, must_not_ask)
        _check("the next time it is pressed without asking", pressed(), ["Consent and Continue"])
        show(privacy, "other.example.test")
        popups.clear_popups(page, ask_with(""))
        _check("another site: you are asked again", (pressed(), len(asked)), ([], 1))
        popups.clear_popups(page, must_not_ask)
        _check("a popup you left alone is not asked about twice", pressed(), [])

        show(_page("We use cookies to improve this site.", ["Accept all", "Reject all"], style="bottom:0;left:0;width:100%;height:80px"))
        popups.clear_popups(page, must_not_ask)
        _check("a cookie banner is rejected", pressed(), ["Reject all"])
        show(_page("We use cookies to improve this site.", ["Accept all"], style="bottom:0;left:0;width:100%;height:80px"))
        popups.clear_popups(page, must_not_ask)
        _check("a cookie banner with only Accept is left alone", pressed(), [])

        for label, html in (
            ("a sign-in box is not touched", _page("Sign in to continue to your account", ["Continue"], "<input type=password>")),
            ("a bot check is not touched", _page("Please confirm you are not a robot", ["Continue"])),
            ("a form in a popup is not touched", _page("Tell us about yourself", ["Next"], FORM)),
        ):
            show(html)
            popups.clear_popups(page, must_not_ask)
            _check(label, pressed(), [])
        show(FORM)
        _check("a page without popups", popups.find_popups(page), [])

        set_parking(True)
        show(_page("Join our newsletter for job tips", ["No thanks"]))
        popups.clear_popups(page, must_not_ask)
        _check("a run that parks jobs never asks", pressed(), [])
        _check("the popup is named in the parked reason", popups.popup_note(page).startswith("; popup open: Join our newsletter"), True)

        popup_list.add("", "Join our newsletter", "No thanks")
        served["html"] = _page("Join our newsletter for job tips", ["No thanks"])
        frame = open_generic_form(page, "https://any.example.test/job")
        _check("an entry for every site works while opening a form", (frame is not None, pressed()), (True, ["No thanks"]))

        for button in ("Submit application", "Sign in"):
            try:
                popup_list.add("", "Some popup text", button)
                raise AssertionError(f"{button} was accepted")
            except ValueError:
                print(f"ok  {button!r} can't be added")
        popup_list.remove(1)
        _check("an entry can be removed", len(popup_list.load()), 1)
        browser.close()
    print("\nAll popup checks passed.")


if __name__ == "__main__":
    main()
