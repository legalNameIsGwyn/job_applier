"""Is a job posting still open? Asks the site itself.

check_open(url) returns "open", "closed", "maybe_closed" or "unknown" (the site didn't say, or couldn't be reached).
Greenhouse, Lever, Ashby, Workday, freehire and LinkedIn postings are checked through their own public data; Indeed is read in a
browser (still_open/indeed_browser.py); anything else is judged from the page's text. Text alone only counts as "closed"
on LinkedIn and Indeed; on other sites it returns "maybe_closed" (a warning, never recorded). "unknown" is never
treated as closed.
"""

import re
from urllib.parse import urlsplit

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None

from still_open.closed_text import closed_in_text
from still_open.indeed_browser import check_indeed
from still_open.indeed_policy import indeed_check_on

HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json, text/html"}

# Page text that says "closed" is only trusted on these sites. Anywhere else it is just a warning.
TEXT_TRUSTED_HOSTS = ("linkedin.com", "indeed.com")


def _get(url: str, get=None):
    get = get or (requests.get if requests else None)
    if get is None:
        return None
    try:
        return get(url, timeout=15, headers=HEADERS, allow_redirects=True)
    except Exception:
        return None


def _by_status(resp) -> str | None:
    """open/closed/unknown from an API response where 200 = exists and 404/410 = gone."""
    if resp is None:
        return "unknown"
    if resp.status_code in (404, 410):
        return "closed"
    return "open" if resp.status_code == 200 else "unknown"


def _linkedin(parts, get) -> str:
    m = re.search(r"/jobs/view/(?:[^/]*-)?(\d+)", parts.path)
    if not m:
        return "unknown"
    resp = _get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{m.group(1)}", get)
    if resp is None or resp.status_code == 429:
        return "unknown"
    if resp.status_code in (404, 410) or closed_in_text(resp.text):
        return "closed"
    return "open" if resp.status_code == 200 else "unknown"


def _ashby(path: list[str], get) -> str:
    resp = _get(f"https://api.ashbyhq.com/posting-api/job-board/{path[0]}", get)
    if resp is None or resp.status_code != 200:
        return "unknown"
    try:
        jobs = resp.json().get("jobs", [])
    except ValueError:
        return "unknown"
    return "open" if any(path[1] in (j.get("jobUrl", "") + j.get("applyUrl", "") + str(j.get("id", ""))) for j in jobs) else "closed"


def _workday(host: str, path: list[str], get) -> str:
    i = path.index("job")
    tenant, site = host.split(".")[0], path[i - 1]
    resp = _get(f"https://{host}/wday/cxs/{tenant}/{site}/job/{'/'.join(path[i + 1:])}", get)
    if resp is not None and resp.status_code == 200:
        try:
            return "closed" if resp.json().get("jobPostingInfo", {}).get("canApply") is False else "open"
        except ValueError:
            return "unknown"
    return _by_status(resp) if resp is not None and resp.status_code in (404, 410) else "unknown"


def _any_page(url: str, host: str, get) -> str:
    """Any other site: read the page. Its text is only trusted on LinkedIn and Indeed; elsewhere it is just a warning."""
    resp = _get(url, get)
    if resp is None:
        return "unknown"
    if resp.status_code in (404, 410):
        return "closed"
    if resp.status_code == 200:
        if closed_in_text(resp.text[:30000]):
            return "closed" if host.endswith(TEXT_TRUSTED_HOSTS) else "maybe_closed"
        return "open"
    return "unknown"


def check_open(url: str | None, get=None) -> str:
    """open / closed / maybe_closed / unknown. `get` replaces requests.get (tests)."""
    if not url:
        return "unknown"
    parts = urlsplit(url)
    host, path = parts.netloc.lower(), [p for p in parts.path.split("/") if p]

    if host.endswith("indeed.com") and get is None and indeed_check_on():
        return check_indeed(url)   # Indeed refuses plain requests: a browser reads its "expired" banner
    if host.endswith("linkedin.com"):
        return _linkedin(parts, get)
    if host == "freehire.me" or host.endswith(".freehire.me"):   # freehire's public API says so directly
        from scraping.freehire import check_open as freehire_open
        return freehire_open(url)
    if "greenhouse.io" in host and len(path) >= 3 and path[1] == "jobs":
        return _by_status(_get(f"https://boards-api.greenhouse.io/v1/boards/{path[0]}/jobs/{path[2]}", get))
    if host.endswith("lever.co") and len(path) >= 2:
        return _by_status(_get(f"https://api.lever.co/v0/postings/{path[0]}/{path[1]}", get))
    if host.endswith("ashbyhq.com") and len(path) >= 2:
        return _ashby(path, get)
    if host.endswith("myworkdayjobs.com") and "job" in path and path.index("job") >= 1:
        return _workday(host, path, get)
    return _any_page(url, host, get)
