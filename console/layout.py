"""Laying out text: the left margin, wrapping, headings and clickable links.

Everything prints in one column, INDENT spaces in, so a run reads top to bottom.
"""

import os
import re
import shutil
import textwrap

import config.theme as _theme
from console.colors import COLOR, paint, role

INDENT = "   "
LABEL = 8                                    # say() labels are padded to this width
WIDTH = max(74, min(100, shutil.get_terminal_size((74, 24)).columns - 2))   # stage rules and wrapped text
_ANSI = re.compile(r"\033\[[0-9;]*m")


def visible_len(text: str) -> int:
    return len(_ANSI.sub("", text))


def wrap(text: str, first: str = INDENT, rest: str | None = None, color: str | None = None,
         bold: bool = False, w: int | None = None) -> str:
    """Wrap plain text; first/rest are the leading text of the first and following lines."""
    rest = INDENT if rest is None else rest
    w = w or WIDTH
    room = w - max(visible_len(first), visible_len(rest))
    lines = []
    for part in str(text).split("\n"):   # explicit line breaks are kept
        lines += textwrap.wrap(" ".join(part.split()), room, break_long_words=False,
                               break_on_hyphens=False) or ([""] if lines else [])
    lines = lines or [""]
    body = [paint(ln, color, bold) if color else ln for ln in lines]
    return "\n".join([first + body[0]] + [rest + ln for ln in body[1:]])


def section(title: str, extra: str = "") -> str:
    """A bold heading inside a stage, e.g. 'BEST NEW MATCHES (5+)'."""
    return INDENT + paint(title, role("heading"), True) + (f"  {extra}" if extra else "")


def _hyperlinks() -> bool:
    """Does the terminal show clickable links? CONSOLE_LINKS in config/theme.py overrides the automatic check."""
    forced = getattr(_theme, "CONSOLE_LINKS", None)
    if forced is not None:
        return bool(forced)
    return COLOR and bool(os.environ.get("WT_SESSION") or os.environ.get("TERM_PROGRAM") in ("vscode", "iTerm.app", "WezTerm"))


def link(url: str, text: str = "open posting ↗") -> str:
    """A clickable `text` where the terminal supports it (Windows Terminal, VS Code, iTerm); otherwise the full URL."""
    if _hyperlinks():
        shown = paint(text, role("link"), True)
        return f"\033]8;;{url}\033\\{shown}\033]8;;\033\\"
    return paint(url, role("link"))
