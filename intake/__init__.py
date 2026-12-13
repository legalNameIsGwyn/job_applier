"""Take a job link from the user and turn it into a posting the pipeline understands.

One small module per job board lives in this folder (linkedin.py, indeed.py). Each exposes:

    NAME                      the site name stored in the database ("linkedin", "indeed")
    canonical(url) -> str     the clean link for a posting; raises IntakeError(why) when it isn't a job link
    fetch(url) -> Posting     reads the posting; raises IntakeError(why) when it can't

To support another board later (Greenhouse, Lever, Workday...), add one file with those three names and list it in
SOURCES below. Nothing else needs to change.
"""

from dataclasses import dataclass, field, asdict
from urllib.parse import urlsplit


class IntakeError(Exception):
    """A link that can't be used, or a posting that can't be read. The message is written for the user."""


@dataclass
class Posting:
    site: str
    job_url: str
    title: str = ""
    company: str = ""
    location: str = ""
    description: str = ""
    apply_url: str | None = None
    salary: str | None = None
    applicants: int | None = None
    closed: bool = False
    notes: list = field(default_factory=list)   # things worth telling the user (a missing field, a guess)

    def as_job(self) -> dict:
        """The dict shape the rest of the program uses for a job."""
        job = asdict(self)
        job.pop("applicants"), job.pop("closed"), job.pop("notes")
        return job

    def missing(self) -> list[str]:
        return [name for name in ("title", "company", "location", "description") if not getattr(self, name).strip()]


def clean_text(value) -> str:
    return " ".join(str(value or "").split())


def _sources():
    from intake import indeed, linkedin   # imported here so `import intake` stays light
    return [linkedin, indeed]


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
    """(source module, clean job link) for a LinkedIn or Indeed job link. Raises IntakeError, with the reason, otherwise."""
    url = normalize_input(raw)
    host = urlsplit(url).netloc.lower().split(":")[0]
    for source in _sources():
        if source.owns(host):
            return source, source.canonical(url)
    names = " and ".join(s.NAME.capitalize() for s in _sources())
    raise IntakeError(f"'{host}' isn't a site this command reads yet. Supported: {names}.")


def fetch(raw: str) -> Posting:
    """Check the link, read the posting, and note anything that came back empty."""
    source, url = identify(raw)
    posting = source.fetch(url)
    for name in posting.missing():
        posting.notes.append(f"no {name} found on the page")
    return posting
