"""Teach the program which button to press on a popup, and see what it knows.

    python -m tools.popups                                   the popups it knows
    python -m tools.popups check URL                         open the page (hidden) and say what it would do. Presses no popup button
    python -m tools.popups check URL --apply                 the same, after pressing the page's Apply button first
    python -m tools.popups add "words on it" "Button"        press that button on any site
    python -m tools.popups add "words on it" "Button" --site jobs.example.com     only on that site
    python -m tools.popups remove 2                          forget number 2

Usually you don't need "add": when an unknown popup covers a page in a --parked or --url run, you are shown its buttons
and can let the program remember your choice.
"""

import argparse
import sys
from urllib.parse import urlsplit

from applying.sites import popup_list
from applying.sites.popups import choose_button, find_popups
from console.colors import paint
from console.layout import INDENT, section, wrap


def show_list() -> None:
    entries = popup_list.load()
    print(section("POPUPS IT KNOWS"))
    print(INDENT + paint("Cookie banners: pressed on reject or close, on every site. Never on accept.", "gray"))
    for number, entry in enumerate(entries, 1):
        print()
        print(INDENT + paint(f"{number}. {entry.get('site') or 'every site'}", "white", True) + f"   press \"{entry['button']}\"")
        print(wrap(entry["text"], INDENT + "   ", INDENT + "   ", color="gray"))
    if not entries:
        print(INDENT + "None of your own yet.")


def check(url: str, press_apply: bool) -> None:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1300, "height": 850})
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(6000)
            if press_apply:
                apply = page.locator('a:has-text("Apply"), button:has-text("Apply"), [role=button]:has-text("Apply")').filter(visible=True).first
                apply.click(timeout=5000)
                page.wait_for_timeout(4000)
            site = urlsplit(page.url).netloc.lower()
            popups = find_popups(page)
            print(section("POPUPS ON THE PAGE", site))
            if not popups:
                print(INDENT + "None found." + ("" if press_apply else " If it only shows after pressing Apply, add --apply."))
            for popup in popups:
                button, why = choose_button(site, popup)
                print()
                print(wrap(popup["text"][:300], INDENT, INDENT))
                print(INDENT + paint("buttons  ", "gray") + " | ".join(b["name"] for b in popup["buttons"]))
                what = f"press \"{button['name']}\" ({why})" if button else \
                    "ask you (or leave it alone in --full-auto)" if popup["middle"] else "leave it alone: it doesn't cover the form"
                print(INDENT + paint("it would ", "gray") + paint(what, "green" if button else "yellow"))
        finally:
            browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m tools.popups", description="Popups the program knows how to answer.")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("list", help="the popups it knows (also without a command)")
    add = commands.add_parser("add", help="remember which button to press")
    add.add_argument("text", help="some words from the popup")
    add.add_argument("button", help="the button's name, as shown")
    add.add_argument("--site", default="", help="only on this site, for example jobs.example.com (default: every site)")
    remove = commands.add_parser("remove", help="forget one")
    remove.add_argument("number", type=int)
    look = commands.add_parser("check", help="see what it would do on a page")
    look.add_argument("url")
    look.add_argument("--apply", action="store_true", help="press the page's Apply button first")
    args = parser.parse_args()
    try:
        if args.command == "add":
            site = urlsplit(args.site).netloc if "//" in args.site else args.site
            entry = popup_list.add(site, args.text, args.button)
            print(f"Added: on {entry['site'] or 'every site'}, press \"{entry['button']}\".")
        elif args.command == "remove":
            gone = popup_list.remove(args.number)
            print(f"Removed: {gone.get('site') or 'every site'}, \"{gone['button']}\".")
        elif args.command == "check":
            check(args.url, args.apply)
        else:
            show_list()
    except ValueError as e:
        sys.exit(f"Not done: {e}.")
    except Exception as e:
        if args.command != "check":
            raise
        sys.exit(f"Could not check that page: {' '.join(str(e).split())[:150]}")


if __name__ == "__main__":
    main()
