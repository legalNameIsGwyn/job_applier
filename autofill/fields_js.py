"""Writes firefox_extension/fields.js, the extension's copy of the program's own form scanner (applying/sites/form_scan_js.py)
and of how it recognizes a dropdown's choices and the "Add Work Experience" button.

    python -m autofill.fields_js     # run it after changing one of those, then reload the extension

An extension may only run scripts it brings along, so it can't get the scanner from the helper.
"""

import json

from applying.sites.dropdowns import OPTIONS
from applying.sites.form_scan_js import BESIDE_JS, SCAN_JS
from applying.sites.job_blocks import ADD, ENTRY_NEEDED
from config.settings import PROJECT_DIR

FILE = PROJECT_DIR / "firefox_extension" / "fields.js"


def text() -> str:
    return ("// Written by  python -m autofill.fields_js  from applying/sites/. Don't edit it here.\n"
            f"globalThis.hanapplyScan = {SCAN_JS.strip()};\n\nglobalThis.hanapplyBeside = {BESIDE_JS.strip()};\n\n"
            f"globalThis.hanapplyOptions = {json.dumps(OPTIONS)};\n"
            f"globalThis.hanapplyAddJob = new RegExp({json.dumps(ADD.pattern)}, 'i');\n"
            f"globalThis.hanapplyEntryNeeded = new RegExp({json.dumps(ENTRY_NEEDED.pattern)}, 'i');\nnull;\n")


if __name__ == "__main__":
    FILE.write_text(text(), encoding="utf-8")
    print(f"Wrote {FILE}")
