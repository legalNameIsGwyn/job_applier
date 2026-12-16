"""LinkedIn job links: check them, clean them, read the public posting page (no sign-in, plain web request)."""

import re
import time
from urllib.parse import parse_qs, urlsplit

from add_job.types import clean_text, IntakeError, Posting

NAME = "linkedin"
_sleep = time.sleep   # a name of its own so tests can skip the waiting

_VIEW_ID = re.compile(r"/jobs/view/(?:[^/?#]*?-)?(\d{6,})(?:[/?#]|$)")


def owns(host: str) -> bool:
    return host == "linkedin.com" or host.endswith(".linkedin.com")


def canonical(url: str) -> str:
    """https://www.linkedin.com/jobs/view/<id>  (the form the scraper stores, so the same job is never saved twice)."""
    parts = urlsplit(url)
    job_id = None
    match = _VIEW_ID.search(parts.path)
    if match:
        job_id = match.group(1)
    else:   # a search or collection page with one job selected: ?currentJobId=123
        ids = parse_qs(parts.query).get("currentJobId", [])
        if ids and ids[0].isdigit():
            job_id = ids[0]
    if not job_id:
        raise IntakeError("That's a LinkedIn link, but not to one job. Open the job so its own page shows, "
                          "then copy the link (it looks like linkedin.com/jobs/view/1234567890).")
    return f"https://www.linkedin.com/jobs/view/{job_id}"


def _first(soup, selectors: list[str]) -> str:
    for selector in selectors:
        node = soup.select_one(selector)
        if node and clean_text(node.get_text(" ")):
            return clean_text(node.get_text(" "))
    return ""


def parse(html: str, url: str) -> Posting:
    """A Posting from LinkedIn's public job page HTML. Fields the page doesn't have stay empty."""
    from bs4 import BeautifulSoup
    from scraping import linkedin_page   # its parsers are the ones the normal scrape uses

    soup = BeautifulSoup(html, "html.parser")
    posting = Posting(
        site=NAME, job_url=url,
        title=_first(soup, ["h2.top-card-layout__title", "h1.top-card-layout__title", "h2.topcard__title", "h1"]),
        company=_first(soup, ["a.topcard__org-name-link", "span.topcard__flavor:not(.topcard__flavor--bullet)",
                              "a.top-card-layout__company-url"]),
        location=_first(soup, ["span.topcard__flavor--bullet", "span.top-card-layout__bullet"]),
        description=linkedin_page.parse_description(html),
        apply_url=linkedin_page.parse_apply_link(html),
        applicants=linkedin_page.parse_applicants(html),
        closed=linkedin_page.page_says_closed(html),
    )
    return posting


def fetch(url: str) -> Posting:
    """Read the posting. On a 429 it waits and tries again, like the scraper does: RATE_LIMIT_BACKOFF_SECONDS times the
    try number, up to DESCRIPTION_FETCH_ATTEMPTS tries (both in config/settings.py). Ctrl-C ends the wait."""
    import requests
    from config.settings import DESCRIPTION_FETCH_ATTEMPTS, RATE_LIMIT_BACKOFF_SECONDS
    from scraping import linkedin_page
    from console.lines import tag

    session = requests.Session()
    session.headers.update(linkedin_page.REQUEST_HEADERS)
    job_id = canonical(url).rsplit("/", 1)[-1]
    tries = max(1, int(DESCRIPTION_FETCH_ATTEMPTS))
    html = ""
    for attempt in range(1, tries + 1):
        try:
            html = linkedin_page.fetch_page(session, job_id)
            break
        except linkedin_page.RateLimited:
            if attempt == tries:
                raise IntakeError(f"LinkedIn still says too many requests after {tries} tries. Wait a few minutes "
                                  "(or longer after heavy scraping) and try again.") from None
            wait = RATE_LIMIT_BACKOFF_SECONDS * attempt
            tag("ADDJOB", f"LinkedIn says too many requests (429). Waiting {wait}s... (try {attempt}/{tries}; Ctrl-C to give up)", "warn")
            _sleep(wait)
        except linkedin_page.PostingGone:
            raise IntakeError("LinkedIn says this posting no longer exists.") from None
        except requests.RequestException as e:
            raise IntakeError(f"Couldn't reach LinkedIn ({e.__class__.__name__}). Check your connection.") from None
    if not html.strip():
        raise IntakeError("LinkedIn returned an empty page for this job (it may need a sign-in to view).")
    return parse(html, url)
