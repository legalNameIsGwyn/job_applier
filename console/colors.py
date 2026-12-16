"""Colors for the terminal: the names, what each part of the output is colored, and paint().

Bright ANSI colors that read well on dark and light terminals; they switch off when the output is not a terminal
(piped to a file) or when NO_COLOR is set. Change them in config/theme.py. Importing this also makes the terminal
accept colors (older Windows consoles) and UTF-8.
"""

import os
import re
import sys

import config.theme as _theme

if os.name == "nt":
    os.system("")   # switches ANSI colors on in older Windows consoles

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
_force = getattr(_theme, "CONSOLE_COLOR", None)   # True = always color, False = never (config/theme.py)
COLOR = bool(_force) if _force is not None else sys.stdout.isatty() and not os.environ.get("NO_COLOR")
COLOR_CODES = {
    "red": "91", "green": "92", "yellow": "93", "blue": "94", "magenta": "95", "cyan": "96",
    "white": "97", "gray": "90", "orange": "38;5;208", "gold": "38;5;220", "pink": "38;5;213",
    "lime": "38;5;118", "sky": "38;5;117", "teal": "38;5;80", "lavender": "38;5;183", "mint": "38;5;114",
}

# What each part of the output is colored. These are the defaults; CONSOLE_COLORS in config/theme.py
# overrides any of them. A color is a name from `python -m console.demo --colors`, a number 0-255, or "#rrggbb".
# "auto" (suitability, compat) means green / yellow / gray depending on how high the number is.

DEFAULT_COLORS = {
    "heading": "white", "label": "gray", "value": "white", "rule": "blue",
    "job_title": "white", "company": "sky", "location": "teal", "suitability": "auto", "compat": "auto",
    "site": "pink", "docs": "lavender", "salary": "lime", "blocker": "red", "license": "yellow", "about": 
    "blue", "requires": "gold", "has": "green", "gaps": "orange", "notes": "magenta", "link": "gray",
}
COLORS = {**DEFAULT_COLORS, **getattr(_theme, "CONSOLE_COLORS", {})}

# Color of each [TAG] label. Anything not listed is white. CONSOLE_TAG_COLORS in config/theme.py overrides.

TAG_COLORS = {
    "SCRAPER": "cyan", "FILTER": "yellow", "SCORER": "blue", "PIPELINE": "blue", "DEDUPE": "gray",
    "COMPAT": "sky", "DOCS": "magenta", "APPLY": "green", "BRIDGE": "orange", "CSV": "gold",
    "SUMMARY": "white", "TRACK": "pink",
    "PARKED": "orange"
}
TAG_COLORS.update({k.upper(): v for k, v in getattr(_theme, "CONSOLE_TAG_COLORS", {}).items()})


def _code(color) -> str:
    """ANSI code for a color: a name from _CODES, a number 0-255, or '#rrggbb'. Anything else prints as white."""
    text = str(color).strip()
    if text in COLOR_CODES:
        return COLOR_CODES[text]
    if text.isdigit() and int(text) <= 255:
        return f"38;5;{int(text)}"
    if re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        return "38;2;{};{};{}".format(*(int(text[i:i + 2], 16) for i in (1, 3, 5)))
    return COLOR_CODES["white"]


def role(name: str, auto: str = "white") -> str:
    """The color set for a part of the output (DEFAULT_COLORS, CONSOLE_COLORS); 'auto' gives the color passed in."""
    color = COLORS.get(name, DEFAULT_COLORS.get(name, "white"))
    return auto if str(color) == "auto" else color


def paint(text, color: str, bold: bool = False) -> str:
    if not COLOR:
        return str(text)
    return f"\033[{'1;' if bold else ''}{_code(color)}m{text}\033[0m"


def cmd(text: str) -> str:
    """A shell command the user can run."""
    return paint(text, "cyan", True)


def good(text: str) -> str:
    return paint("✔ ", "green", True) + text


def bad(text: str) -> str:
    return paint("✖ ", "red", True) + text


def warn(text: str) -> str:
    return paint("! ", "yellow", True) + text
