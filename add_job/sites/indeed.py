"""Indeed job links: check them, clean them, and read the posting in a real browser (Indeed refuses plain requests).

The browser is the same saved one apply.py uses (BROWSER_PROFILE_DIR), so your Indeed sign-in carries over. Close any
apply.py window first: one browser profile can't be open twice. If Indeed shows a "verify you are human" page, solve it
in the window; the command waits for you.
"""

import re
import time
from urllib.parse import parse_qs, urlsplit

from add_job.types import clean_text, IntakeError, Posting
from views import ui

NAME = "indeed"

_JK = re.compile(r"^[0-9a-f]{16}$")
WAIT_FOR_YOU_SECONDS = 120   # how long to wait while you solve a check in the window


def owns(host: str) -> bool:
    return host == "indeed.com" or host.endswith(".indeed.com")


def canonical(url: str) -> str:
    """https://<host>/viewjob?jk=<id>  (the form the scraper stores)."""
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    for key in ("jk", "vjk"):   # vjk = the job selected on a search results page
        for value in query.get(key, []):
            if _JK.match(value.lower()):
                return f"https://{parts.netloc.lower()}/viewjob?jk={value.lower()}"
    if "/pagead/" in parts.path or "/rc/clk" in parts.path:
        raise IntakeError("That's an Indeed ad or redirect link, which doesn't say which job it is. Open the job on "
                          "Indeed and copy the link from its own page (it contains viewjob?jk=...).")
    raise IntakeError("That's an Indeed link, but not to one job. Click the job so its own page shows, then copy the "
                      "link (it contains jk=... or vjk=...).")


def _first(soup, selectors: list[str]) -> str:
    for selector in selectors:
        node = soup.select_one(selector)
        if node and clean_text(node.get_text(" ")):
            return clean_text(node.get_text(" "))
    return ""


def parse(html: str, url: str) -> Posting:
    """A Posting from the HTML of Indeed's job page. Fields the page doesn't have stay empty."""
    from bs4 import BeautifulSoup
    from still_open import indeed_browser

    soup = BeautifulSoup(html, "html.parser")
    node = soup.select_one("#jobDescriptionText")
    description = ""
    if node:
        for br in node.find_all("br"):
            br.replace_with("\n")
        for li in node.find_all("li"):
            li.insert(0, "- ")
        description = node.get_text("\n", strip=True)
    title = _first(soup, ['[data-testid="jobsearch-JobInfoHeader-title"]', "h1.jobsearch-JobInfoHeader-title", "h1"])
    title = re.sub(r"\s*-\s*job post\s*$", "", title, flags=re.IGNORECASE)
    return Posting(
        site=NAME, job_url=url, title=title,
        company=_first(soup, ['[data-testid="inlineHeader-companyName"]', '[data-testid="company-name"]',
                              "div.jobsearch-CompanyInfoContainer a"]),
        location=_first(soup, ['[data-testid="inlineHeader-companyLocation"]', '[data-testid="job-location"]',
                               '[data-testid="jobsearch-JobInfoHeader-companyLocation"]']),
        description=description,
        salary=_first(soup, ["#salaryInfoAndJobType", '[data-testid="jobsearch-OtherJobDetailsContainer"] '
                                                      '[aria-label*="Pay"]']) or None,
        closed=indeed_browser.classify(html) == "closed",
    )


def fetch(url: str) -> Posting:
    from still_open import indeed_browser
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise IntakeError("Playwright isn't installed. Run:  pip install playwright   then   playwright install chromium") from None
    import config.apply_settings as cfg

    with sync_playwright() as p:
        try:
            context = getattr(p, cfg.BROWSER).launch_persistent_context(
                str(cfg.BROWSER_PROFILE_DIR), headless=bool(cfg.HEADLESS), slow_mo=cfg.SLOW_MO_MS, no_viewport=True)
        except Exception as e:
            raise IntakeError("Couldn't open the saved browser. Is an apply.py window still open? Close it and "
                              f"try again. ({e.__class__.__name__})") from None
        try:
            page = context.pages[0] if context.pages else context.new_page()
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=cfg.PAGE_TIMEOUT_MS)
            except Exception as e:
                raise IntakeError(f"Indeed didn't load ({e.__class__.__name__}).") from None
            deadline = time.time() + WAIT_FOR_YOU_SECONDS
            html, told = page.content(), False
            while indeed_browser.classify(html) == "unknown" and time.time() < deadline:
                if not told:   # a bot check: leave the window open for the person to solve it
                    ui.show("   Indeed is showing a check page. Solve it in the browser window; waiting up to "
                            f"{WAIT_FOR_YOU_SECONDS} seconds...")
                    told = True
                time.sleep(2)
                html = page.content()
            if indeed_browser.classify(html) == "unknown":
                raise IntakeError("Indeed never showed the posting (a check page, or the link isn't a job page).")
            return parse(html, url)
        finally:
            context.close()
