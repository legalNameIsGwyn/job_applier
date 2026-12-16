"""LinkedIn's public posting page: downloading it and reading the description, applicants and apply link out of it."""

import html as _html
import re
from urllib.parse import parse_qs, unquote, urlsplit

try:  # both are normally installed alongside jobspy
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    requests = None
    BeautifulSoup = None

from config.settings import DESCRIPTION_FETCH_TIMEOUT, USER_AGENT
from still_open.closed_text import closed_in_text

LINKEDIN_JOB_API = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"
REQUEST_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept-Language": "en-US,en;q=0.9",
}


class RateLimited(Exception):
    """LinkedIn answered 429 (too many requests)."""


class PostingGone(Exception):
    """LinkedIn answered 404 or 410: the posting no longer exists."""


def linkedin_job_id(url: str) -> str | None:
    """Extract the numeric job id from a linkedin.com/jobs/view/... URL."""
    match = re.search(r"/view/(?:.*?-)?(\d+)(?:[/?#]|$)", url or "")
    return match.group(1) if match else None


def parse_description(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    node = (
        soup.select_one("div.show-more-less-html__markup")
        or soup.select_one("div.description__text")
    )
    if not node:
        return ""
    for tag in node.find_all(["b", "strong", "i", "em", "u", "a", "span"]):
        tag.unwrap()  # keep inline formatting from splitting sentences
    node = BeautifulSoup(str(node), "html.parser")  # re-parse to merge split text
    for br in node.find_all("br"):
        br.replace_with("\n")
    for li in node.find_all("li"):
        li.insert(0, "- ")
    return node.get_text("\n", strip=True)


def parse_applicants(html: str) -> int | None:
    """Applicant count from the public job page ('42 applicants', 'Over 200 applicants').
    None when there is no count, or it only says 'Be among the first 25 applicants'."""
    node = BeautifulSoup(html, "html.parser").select_one(".num-applicants__caption")
    if not node:
        return None
    text = node.get_text(" ", strip=True).lower()
    match = re.search(r"(\d[\d,]*)", text)
    if not match or "first" in text:
        return None
    number = int(match.group(1).replace(",", ""))
    return number + 1 if ("over" in text or "more than" in text) else number


def _unwrap_external(link: str) -> str | None:
    """The employer's URL from a LinkedIn redirect like .../externalApply/123?url=<encoded>, else None."""
    link = _html.unescape(link).strip().strip('"\' ')
    query = parse_qs(urlsplit(link).query)
    target = unquote(query["url"][0]) if "url" in query else link
    if re.match(r"https?%3a", target, re.I):  # encoded twice
        target = unquote(target)
    host = urlsplit(target).netloc.lower()
    if not target.lower().startswith("http") or not host or host.endswith("linkedin.com"):
        return None
    return target


def parse_apply_link(html: str) -> str | None:
    """The employer's own application URL from a LinkedIn job page, or None (e.g. Easy Apply).

    LinkedIn's public job page carries the Apply button's link in a hidden <code id="applyUrl">
    comment and on the button itself, as a redirect holding the employer's URL in ?url=...
    All the places it can appear are checked.
    """
    candidates = []
    
    # Pattern 1: Hidden applyUrl comment (current)
    candidates.extend(re.findall(r'id="applyUrl"[^>]*>\s*<!--\s*"?(.*?)"?\s*-->', html, re.S))
    
    # Pattern 2: Data attributes on apply button
    candidates.extend(re.findall(r'data-.*?apply.*?"\s*:\s*"([^"]+)"', html))
    
    # Pattern 3: Job description section
    candidates.extend(re.findall(r'<div[^>]*class="job-description[^>]*>(.*?)</div>', html, re.S))
    
    # Pattern 4: Application link in description
    candidates.extend(re.findall(r'<a[^>]*href="([^"]*apply[^"]*)"', html))
    
    # Pattern 5: JSON in script tags
    candidates.extend(re.findall(r'externalApply/\d+\?[^"]*"', html))
    
    for link in candidates:
        target = _unwrap_external(link)
        if target:
            return target
    return None


def fetch_page(session, job_id: str) -> str:
    """The HTML of LinkedIn's public job posting ('' if unavailable). Raises _RateLimited on 429."""
    resp = session.get(LINKEDIN_JOB_API.format(job_id=job_id), timeout=DESCRIPTION_FETCH_TIMEOUT)
    if resp.status_code == 429:
        raise RateLimited()
    if resp.status_code in (404, 410):
        raise PostingGone()
    return resp.text if resp.status_code == 200 else ""


def page_says_closed(page: str) -> bool:
    """True when LinkedIn's posting page says it is closed. The description itself is cut out first, so a posting
    that merely contains words like 'no longer accepting' is not mistaken for a closed one."""
    soup = BeautifulSoup(page, "html.parser")
    for node in soup.select("div.show-more-less-html__markup, div.description__text"):
        node.decompose()
    return closed_in_text(str(soup))
