"""Is an Indeed posting still open? Reads the page in a real browser and looks for Indeed's own "expired" banner.

Indeed refuses plain HTTP requests, so still_open/check_url.py can't read its pages. Here a browser opens the posting and
the answer comes from what the page shows:

    "This job has expired on Indeed" banner       -> "closed"
    a normal job page (title, description)         -> "open"
    a bot check, a blocked or unreadable page      -> "unknown"   (never guessed; the job goes to "check yourself")

After the first bot check in a run the rest of the Indeed jobs are left alone until the next run.

The browser is opened once per run, with no login and no saved profile (so it can't clash with apply.py), and it is
driven from its own thread because Playwright's sync API can't run inside find.py's asyncio loop.
"""

import atexit
import re
from concurrent.futures import ThreadPoolExecutor
from views import ui


# The banner in the page's visible text. Scripts and styles are ignored, so a JSON blob can't trigger it.
EXPIRED = re.compile(r"this job has expired on indeed", re.IGNORECASE)

# A bot check or block page instead of the posting.
CHALLENGE = re.compile(r"verify you are (a )?human|just a moment|additional verification required|checking your browser|"
                       r"press (and|&) hold|unusual traffic|are you a robot|access denied|enable javascript and cookies",
                       re.IGNORECASE)

# Proof that the posting itself loaded (Indeed's own test ids for the job page).
JOB_PAGE = re.compile(r'data-testid="(vj-job-title|viewjob-main-content|desktop-job-header)"|jobsearch-JobInfoHeader')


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
            ui.tag("AVAILABILITY", f"Could not open a browser to check Indeed jobs ({type(e).__name__}). "
                   "Run: playwright install chromium", "warn")
            return "unknown"
        if self.blocked:
            ui.tag("AVAILABILITY", "Indeed showed a bot check. The other Indeed jobs are left for the next run.", "warn")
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


def check_indeed(url: str) -> str:
    """open / closed / unknown for one Indeed posting (opens the browser the first time)."""
    return _browser.check(url)


def close_indeed_browser() -> None:
    """Close the browser (and forget a bot check, so the next run starts fresh)."""
    _browser.close()
    _browser.blocked = False
