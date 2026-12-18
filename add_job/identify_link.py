"""Take a job link from the user and turn it into a posting the pipeline understands.

One small module per job board lives in add_job/sites/ (linkedin.py, indeed.py, freehire.py). Each exposes:

    NAME                      the site name stored in the database ("linkedin", "indeed", "freehire")
    canonical(url) -> str     the clean link for a posting; raises IntakeError(why) when it isn't a job link
    fetch(url) -> Posting     reads the posting; raises IntakeError(why) when it can't

To support another board later (Greenhouse, Lever, Workday...), add one file with those three names and list it in
SOURCES below. Nothing else needs to change.
"""

from urllib.parse import urlsplit

from add_job.sites import freehire, indeed, linkedin
from add_job.types import IntakeError

SOURCES = [linkedin, indeed, freehire]


def normalize_input(raw: str) -> str:
    """What the user typed or pasted, trimmed, with https:// added when they left the scheme off."""
    text = (raw or "").strip().strip("<>\"'")
    if not text:
        raise IntakeError("No link given.")
    if " " in text:
        raise IntakeError("That has spaces in it. Paste the job's link by itself.")
    if "://" not in text:
        text = "https://" + text
    try:
        parts = urlsplit(text)
    except ValueError:
        raise IntakeError("That doesn't look like a web link.") from None
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise IntakeError("That doesn't look like a web link (it should start with https://).")
    return text


def identify(raw: str):
    """(source module, clean job link) for a LinkedIn, Indeed or freehire job link. Raises IntakeError, with the reason, otherwise."""
    url = normalize_input(raw)
    host = urlsplit(url).netloc.lower().split(":")[0]
    for source in SOURCES:
        if source.owns(host):
            return source, source.canonical(url)
    names = ", ".join({"linkedin": "LinkedIn", "freehire": "freehire"}.get(s.NAME, s.NAME.capitalize()) for s in SOURCES)
    raise IntakeError(f"'{host}' isn't a site this command reads yet. Supported: {names}.")
