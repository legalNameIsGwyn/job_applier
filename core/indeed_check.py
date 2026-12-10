"""Is an Indeed posting still open? Reads the page in a real browser and looks for Indeed's own "expired" banner.

Indeed refuses plain HTTP requests, so core/job_status.py can't read its pages. Here a browser opens the posting and the
answer comes from what the page shows:

    "This job has expired on Indeed" banner       -> "closed"
    a normal job page (title, description)         -> "open"
    a bot check, a blocked or unreadable page      -> "unknown"   (never guessed; the job goes to "check yourself")

Only stale jobs are looked at (see is_stale): added at least INDEED_STALE_DAYS days ago and not checked within that many
days. After the first bot check in a run the rest of the Indeed jobs are left alone until the next run.

The browser is opened once per run, with no login and no saved profile (so it can't clash with apply_jobs.py), and it is
driven from its own thread because Playwright's sync API can't run inside main.py's asyncio loop.
"""

import atexit
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from urllib.parse import urlsplit

import config.settings as _settings
from core.console import tag

# The banner in the page's visible text. Scripts and styles are ignored, so a JSON blob can't trigger it.
EXPIRED = re.compile(r"this job has expired on indeed", re.IGNORECASE)
# A bot check or block page instead of the posting.
CHALLENGE = re.compile(r"verify you are (a )?human|just a moment|additional verification required|checking your browser|"
                       r"press (and|&) hold|unusual traffic|are you a robot|access denied|enable javascript and cookies",
                       re.IGNORECASE)
# Proof that the posting itself loaded (Indeed's own test ids for the job page).
JOB_PAGE = re.compile(r'data-testid="(vj-job-title|viewjob-main-content|desktop-job-header)"|jobsearch-JobInfoHeader')


def is_indeed(url: str | None) -> bool:
    try:
        return urlsplit(url or "").netloc.lower().endswith("indeed.com")
    except ValueError:
        return False


def enabled() -> bool:
    return bool(getattr(_settings, "INDEED_BROWSER_CHECK", True))


def stale_days() -> float:
    return float(getattr(_settings, "INDEED_STALE_DAYS", 14) or 0)


def _as_day(value) -> date | None:
    """A date from a date, a datetime or "YYYY-MM-DD..." text; None when it isn't one."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def is_stale(added, checked, days: float | None = None, today: date | None = None) -> bool:
    """True when an Indeed job is worth opening: it was added at least `days` days ago AND was not checked within `days`
    days. `added` and `checked` are dates or "YYYY-MM-DD..." text. A date nobody knows counts as old, so the job is
    not skipped for want of one. days = 0 means every job."""
    days = stale_days() if days is None else days
    today = today or date.today()
    added, checked = _as_day(added), _as_day(checked)
    if added is not None and (today - added).days < days:
        return False
    if checked is not None and (today - checked).days < days:
        return False
    return True


def classify(html: str, text: str | None = None) -> str:
    """open / closed / unknown from a posting page's HTML (and its visible text, when the browser gives it)."""
    html = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1\s*>|<!--.*?-->", " ", html or "")
    if text is None:
        text = re.sub(r"(?s)<[^>]+>", " ", html)
    if EXPIRED.search(text):
        return "closed"
    if CHALLENGE.search(text):
        return "unknown"
    return "open" if JOB_PAGE.search(html) else "unknown"


class _Browser:
    """One browser for the run, used only from its own single thread."""

    def __init__(self):
        self._pool: ThreadPoolExecutor | None = None
        self._pw = self._browser = self._context = None
        self.blocked = False
        self.broken = False
        self.setup = None   # tests: a function that receives the new context (for example to route requests)

    def _run(self, fn, *args):
        if self._pool is None:
            self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="indeed-check")
        return self._pool.submit(fn, *args).result()

    def _start(self):
        from playwright.sync_api import sync_playwright
        import config.apply_settings as cfg
        kind = getattr(cfg, "BROWSER", "chromium")
        self._pw = sync_playwright().start()
        args = ["--start-minimized"] if kind == "chromium" else []
        self._browser = getattr(self._pw, kind).launch(headless=bool(getattr(cfg, "HEADLESS", False)), args=args)
        self._context = self._browser.new_context()
        if self.setup:
            self.setup(self._context)

    def _check(self, url: str) -> str:
        if self._context is None:
            self._start()
        page = self._context.new_page()
        try:
            page.goto(url, timeout=30000, wait_until="domcontentloaded")
            page.wait_for_timeout(2500)
            html = page.content()
            try:
                text = page.inner_text("body", timeout=5000)
            except Exception:
                text = None
            status = classify(html, text)
            if status == "unknown" and CHALLENGE.search(text or re.sub(r"(?s)<[^>]+>", " ", html)):
                self.blocked = True
            return status
        except Exception:
            return "unknown"
        finally:
            try:
                page.close()
            except Exception:
                pass

    def check(self, url: str) -> str:
        if self.blocked or self.broken:
            return "unknown"
        try:
            status = self._run(self._check, url)
        except Exception as e:   # Playwright missing, no browser installed, ...
            self.broken = True
            tag("AVAILABILITY", f"Could not open a browser to check Indeed jobs ({type(e).__name__}). "
                "Run: playwright install chromium", "warn")
            return "unknown"
        if self.blocked:
            tag("AVAILABILITY", "Indeed showed a bot check. The other Indeed jobs are left for the next run.", "warn")
        return status

    def _stop(self):
        for thing in (self._context, self._browser):
            try:
                if thing:
                    thing.close()
            except Exception:
                pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        self._pw = self._browser = self._context = None

    def close(self):
        if self._pool is None:
            return
        try:
            self._run(self._stop)
        finally:
            self._pool.shutdown(wait=True)
            self._pool = None


_browser = _Browser()
atexit.register(lambda: _browser.close())


def check(url: str) -> str:
    """open / closed / unknown for one Indeed posting (opens the browser the first time)."""
    return _browser.check(url)


def close() -> None:
    """Close the browser (and forget a bot check, so the next run starts fresh)."""
    _browser.close()
    _browser.blocked = False
