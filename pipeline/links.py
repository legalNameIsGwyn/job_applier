"""The freehire job links given to find.py with --link and --links-file."""

import re
import sys
from pathlib import Path

from scraping.freehire import slug_from_link

_FREEHIRE_LINK_RE = re.compile(r"(?:https?://)?(?:www\.)?freehire\.me/[^\s<>\"')\]]+", re.I)


def read_links(links: list[str] | None, files: list[str] | None) -> list[str]:
    """The links from --link, then the ones in each --links-file, in order. Exits with a message if a file
    can't be read or holds no freehire job link, or if a --link isn't one."""
    found = []
    for link in links or []:
        if not slug_from_link(link):
            sys.exit(f"Not a freehire job link: {link}\n(expected https://freehire.me/jobs/<slug>)")
        found.append(link)
    for name in files or []:
        try:
            text = Path(name).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            sys.exit(f"Could not read {name}: {e}")
        in_file = [m.group(0).rstrip(".,;") for m in _FREEHIRE_LINK_RE.finditer(text)]
        in_file = [link for link in in_file if slug_from_link(link)]
        if not in_file:
            sys.exit(f"No freehire job links found in {name}")
        found.extend(in_file)
    return found
