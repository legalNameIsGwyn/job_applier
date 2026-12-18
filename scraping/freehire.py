"""freehire (https://freehire.me): search it, and read single postings from links you paste.

freehire is a free job aggregator with a public JSON API that needs no key or account
(300 requests per minute per IP; see https://freehire.me/llms.txt). The API is used instead
of the web pages: one search call returns every hit's full description, so no page is fetched
per job, and a link is read with one call per posting.

search()      one search term -> a DataFrame in the same columns JobSpy returns (site, job_url,
              title, company, location, description, job_url_direct, salary columns...)
fetch_links() freehire job links -> the same DataFrame, one row per link that could be read
resolve_apply_link()  the employer page freehire's "apply" redirect leads to (used by applying/links/employer_links.py)

Every job's job_url is its canonical freehire page, https://freehire.me/jobs/<slug>, whichever
form of link it came from, so a job is never handled twice.
"""

import math
import re
import time
from urllib.parse import urlsplit

import pandas as pd

import config.settings as _settings
from config.settings import DESCRIPTION_FETCH_TIMEOUT
from views.ui import tag

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None

API = "https://freehire.me/api/v1"
JOB_PAGE = "https://freehire.me/jobs/{slug}"
GO_LINK = API + "/go/{slug}?src=api"   # freehire's apply redirect; it forwards to the employer's page

# freehire asks API clients to name themselves, so it can warn before a limit or a field changes.
HEADERS = {
    "User-Agent": "job_applier/1.0 (+https://github.com/legalNameIsGwyn/job_applier)",
    "Accept": "application/json",
}
PAGE_SIZE = 100          # the API's maximum per request
MAX_RESULTS = 1000       # the API allows offset + limit up to 10000; this is far more than one search needs

# freehire's salary period -> the interval words format_salary() reads (JobSpy's).
_PERIODS = {"year": "yearly", "yearly": "yearly", "annual": "yearly", "month": "monthly", "monthly": "monthly",
            "week": "weekly", "weekly": "weekly", "day": "daily", "daily": "daily", "hour": "hourly", "hourly": "hourly"}

_SLUG = r"[a-z0-9][a-z0-9-]*[a-z0-9]"
_LINK_RE = re.compile(rf"/(?:api/v1/(?:go|jobs|agent/jobs|data/jobs)|jobs)/({_SLUG})/?$", re.I)


class FreehireError(Exception):
    """The freehire API could not be reached or answered with an error."""


# ----------------------------------------------------------------------------- links

def is_freehire_link(url: str | None) -> bool:
    host = urlsplit(str(url or "").strip()).netloc.lower()
    return host == "freehire.me" or host.endswith(".freehire.me")


def slug_from_link(url: str | None) -> str | None:
    """The posting's slug from any freehire job link, or None.

    Accepts https://freehire.me/jobs/<slug> (with or without ?utm_... or #...), the apply redirect
    /api/v1/go/<slug>, the API's /api/v1/jobs/<slug>, and links without the https:// part.
    """
    text = str(url or "").strip()
    if not text:
        return None
    if not re.match(r"https?://", text, re.I):
        text = "https://" + text
    if not is_freehire_link(text):
        return None
    match = _LINK_RE.search(urlsplit(text).path)
    if not match or match.group(1).lower() in ("search", "facets"):
        return None
    return match.group(1).lower()


def job_url(slug: str) -> str:
    """The canonical page of a posting: the job_url the database keys it by."""
    return JOB_PAGE.format(slug=slug)


def canonical_link(url: str) -> str | None:
    """Any freehire job link -> https://freehire.me/jobs/<slug> (None if it isn't one)."""
    slug = slug_from_link(url)
    return job_url(slug) if slug else None


# ----------------------------------------------------------------------------- the API

def _session():
    if requests is None:
        raise FreehireError("'requests' is needed for freehire: pip install requests")
    session = requests.Session()
    session.headers.update(HEADERS)
    return session


def _get(session, path: str, params=None, attempts: int = 3):
    """GET an API path and return the decoded JSON. 404 -> None. Waits out a 429 (the API says how long)."""
    for attempt in range(1, attempts + 1):
        try:
            resp = session.get(API + path, params=params, timeout=DESCRIPTION_FETCH_TIMEOUT)
        except requests.RequestException as e:
            if attempt == attempts:
                raise FreehireError(f"could not reach freehire: {e}") from e
            time.sleep(2 * attempt)
            continue
        if resp.status_code == 404:
            return None
        if resp.status_code == 429 and attempt < attempts:
            wait = resp.headers.get("Retry-After") or resp.headers.get("X-RateLimit-Reset") or 30
            try:
                wait = min(float(wait), 120)
            except ValueError:
                wait = 30
            tag("FREEHIRE", f"Rate limited (429), waiting {wait:g}s... (try {attempt}/{attempts})", "warn")
            time.sleep(wait)
            continue
        if resp.status_code != 200:
            raise FreehireError(f"freehire answered {resp.status_code} for {path}")
        try:
            return resp.json()
        except ValueError as e:
            raise FreehireError(f"freehire sent something that isn't JSON for {path}") from e
    raise FreehireError(f"freehire kept rate limiting {path}")


def _warn_ignored(meta: dict | None) -> None:
    """The API drops parameters and values it doesn't know and says so; pass that on, so a typo in
    FREEHIRE_FILTERS doesn't silently search the whole catalogue."""
    meta = meta or {}
    for item in meta.get("ignored_params") or []:
        hint = f" (did you mean {item['did_you_mean']}?)" if item.get("did_you_mean") else ""
        tag("FREEHIRE", f"freehire ignored the filter '{item.get('param')}'{hint}: check FREEHIRE_FILTERS", "warn")
    for param, values in (meta.get("ignored_values") or {}).items():
        tag("FREEHIRE", f"freehire doesn't know {param}={', '.join(map(str, values))}: that filter matches nothing", "warn")


def _text(html: str) -> str:
    """Plain text from a posting's stored HTML (getJob serves HTML only)."""
    if not html or "<" not in html:
        return (html or "").strip()
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return re.sub(r"<[^>]+>", " ", html).strip()
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.find_all(["b", "strong", "i", "em", "u", "a", "span"]):
        node.unwrap()   # keep inline formatting from splitting sentences
    soup = BeautifulSoup(str(soup), "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for li in soup.find_all("li"):
        li.string = "- " + li.get_text(" ", strip=True)   # one line per bullet, dash included
    return soup.get_text("\n", strip=True)


def _row(job: dict) -> dict:
    """One API job -> one row in JobSpy's column names, which the rest of the program reads."""
    slug = job.get("public_slug") or job.get("slug") or ""
    enrichment = job.get("enrichment") or {}
    salary = job.get("salary") or {}
    period = str(salary.get("period") or enrichment.get("salary_period") or "").lower()
    remote = job.get("remote")
    if remote is None:
        remote = "remote" in (job.get("work_mode") or [])
    return {
        "site": "freehire",
        "job_url": job_url(slug),
        # The employer's own link is only served on freehire's paid plans; applying/links/employer_links.py follows the
        # apply redirect instead (resolve_apply_link), only when you actually apply.
        "job_url_direct": job.get("url") or None,
        "title": (job.get("title") or "").strip(),
        "company": (job.get("company") or "").strip(),
        "location": (job.get("location") or "").strip(),
        "description": _text(job.get("description") or ""),
        "date_posted": job.get("posted_at"),
        "is_remote": bool(remote),
        "job_type": job.get("employment_type") or enrichment.get("employment_type"),
        "min_amount": salary.get("min", enrichment.get("salary_min")),
        "max_amount": salary.get("max", enrichment.get("salary_max")),
        "currency": salary.get("currency") or enrichment.get("salary_currency"),
        "interval": _PERIODS.get(period, period or None),
        "closed": bool(job.get("closed_at")),
        "freehire_source": job.get("source"),   # the board freehire found it on (linkedin, greenhouse...)
    }


def _frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    if df.empty:
        df = pd.DataFrame(columns=["site", "job_url", "job_url_direct", "title", "company", "location",
                                   "description", "closed"])
    return df


def _geography(location: str) -> dict:
    """LOCATION ('Norfolk, VA', 'Remote', 'Germany') -> freehire's geography filters.

    'Remote' becomes work_mode=remote. Otherwise the part before the first comma is used as a
    city; FREEHIRE_FILTERS can name cities, metros, countries or regions directly instead.
    """
    location = (location or "").strip()
    if not location:
        return {}
    if location.lower() in ("remote", "anywhere", "worldwide"):
        return {"work_mode": "remote"}
    return {"cities": location.split(",")[0].strip()}


def search(search_term: str, location: str, results_wanted: int, hours_old: int | None = None,
           session=None) -> pd.DataFrame:
    """Search freehire for one term and return up to results_wanted jobs, newest first, descriptions included.

    Filters: the location (see _geography), hours_old (rounded up to whole days, the API's unit), and
    whatever FREEHIRE_FILTERS in config/settings.py adds (it replaces the location filter if it names
    any geography). Closed postings never come back from a search.
    """
    session = session or _session()
    extra = dict(getattr(_settings, "FREEHIRE_FILTERS", None) or {})
    geography_keys = ("cities", "metros", "countries", "regions", "work_mode")
    params = {} if any(k in extra for k in geography_keys) else _geography(location)
    params.update(extra)
    params.update({"q": search_term, "description_format": "text", "sort": "posted_at"})
    if hours_old:
        params["posted_within_days"] = max(1, math.ceil(hours_old / 24))

    wanted = max(0, min(int(results_wanted or 0), MAX_RESULTS))
    rows, offset = [], 0
    while len(rows) < wanted:
        page = _get(session, "/agent/jobs/search",
                    {**params, "limit": min(PAGE_SIZE, wanted - len(rows)), "offset": offset}) or {}
        if offset == 0:
            _warn_ignored(page.get("meta"))
        jobs = page.get("data") or []
        rows.extend(_row(j) for j in jobs if j.get("public_slug"))
        offset += len(jobs)
        total = (page.get("meta") or {}).get("total") or 0
        if not jobs or offset >= total:
            break
    return _frame(rows[:wanted])


def get_job(slug: str, session=None) -> dict | None:
    """One posting by slug, as a row (None if freehire has no such posting)."""
    found = _get(session or _session(), f"/jobs/{slug}")
    if not found:
        return None
    job = found.get("data", found)
    return _row(job) if job.get("public_slug") or job.get("slug") else None


def fetch_links(links: list[str], session=None, delay: float = 0.3) -> pd.DataFrame:
    """Read each freehire job link and return the postings as rows (closed ones have closed=True).

    A link that isn't a freehire job link, or that freehire doesn't know, is reported and skipped.
    The same posting given twice (in different link forms) is read once.
    """
    session = session or _session()
    rows, seen = [], set()
    for n, link in enumerate(links, start=1):
        slug = slug_from_link(link)
        if not slug:
            tag("FREEHIRE", f"Skipped {link!r}: not a freehire job link (expected https://freehire.me/jobs/...)", "warn")
            continue
        if slug in seen:
            continue
        seen.add(slug)
        tag("FREEHIRE", f"Reading {n}/{len(links)}: {job_url(slug)}")
        try:
            row = get_job(slug, session)
        except FreehireError as e:
            tag("FREEHIRE", f"Could not read it: {e}", "warn")
            continue
        if row is None:
            tag("FREEHIRE", "freehire has no such posting (the link may be wrong, or the posting was removed).", "warn")
            continue
        tag("FREEHIRE", f"Got {row['title']} · {row['company']}"
            + (" (closed)" if row["closed"] else f" ({len(row['description']):,} characters)"), "warn" if row["closed"] else "ok")
        rows.append(row)
        if n < len(links):
            time.sleep(delay)
    return _frame(rows)


def check_open(url: str, session=None) -> str:
    """'open', 'closed' or 'unknown' for a freehire job link (used by still_open.check_url.check_open)."""
    slug = slug_from_link(url)
    if not slug:
        return "unknown"
    try:
        found = _get(session or _session(), f"/jobs/{slug}", attempts=1)
    except FreehireError:
        return "unknown"
    if found is None:
        return "closed"
    job = found.get("data", found)
    return "closed" if job.get("closed_at") else "open"


def resolve_apply_link(url: str, session=None) -> str | None:
    """The page freehire's apply redirect forwards to (the employer's posting, or the board it came
    from, e.g. LinkedIn), or None. One request; the redirect itself is not followed further."""
    slug = slug_from_link(url)
    if not slug:
        return None
    session = session or _session()
    try:
        resp = session.get(GO_LINK.format(slug=slug), allow_redirects=False, timeout=DESCRIPTION_FETCH_TIMEOUT)
    except requests.RequestException:
        return None
    target = resp.headers.get("Location") if resp.status_code in (301, 302, 303, 307, 308) else None
    if not target or not target.lower().startswith("http") or is_freehire_link(target):
        return None
    return re.sub(r"[?&]utm_source=freehire\.me$", "", target)
