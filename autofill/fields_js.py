"""Writes firefox_extension/fields.js, the extension's copy of the program's own form scanner (applying/sites/form_scan_js.py).

    python -m autofill.fields_js     # run it after changing the scanner, then reload the extension

An extension may only run scripts it brings along, so it can't get the scanner from the helper.
"""

from applying.sites.form_scan_js import BESIDE_JS, SCAN_JS
from config.settings import PROJECT_DIR

FILE = PROJECT_DIR / "firefox_extension" / "fields.js"


def text() -> str:
    return ("// Written by  python -m autofill.fields_js  from applying/sites/form_scan_js.py. Don't edit it here.\n"
            f"globalThis.hanapplyScan = {SCAN_JS.strip()};\n\nglobalThis.hanapplyBeside = {BESIDE_JS.strip()};\nnull;\n")


if __name__ == "__main__":
    FILE.write_text(text(), encoding="utf-8")
    print(f"Wrote {FILE}")
