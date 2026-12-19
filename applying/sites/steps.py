"""What the multi-page fillers (workday.py, generic_site.py) share: reading the page, stopping when a page needs you, and
logging a run.
"""

from applying.park_reasons import Blocked, can_help, FIELDS_NEED_YOU, get_help, STUCK
from applying.report import set_fixed_aside
from runtime import run_log
from runtime.run_mode import parking_enabled


def visible(locator) -> bool:
    try:
        return locator.count() > 0 and locator.first.is_visible()
    except Exception:
        return False


def body_text(page) -> str:
    try:
        return page.inner_text("body", timeout=5000)[:20000]
    except Exception:
        return ""


def park_or_stop_here(report, stuck: bool, where: str, show) -> bool:
    """A page that needs you, in a run that parks jobs. Raises Blocked when the page did not change; True means stop on
    this page (its fields need you). False = nothing to do here, or you are present: ask."""
    if can_help():
        get_help(FIELDS_NEED_YOU if report.attention else STUCK, "; ".join(" ".join(label.split())[:60] for label, _why in report.attention)[:300] or where)
        set_fixed_aside(report)
        return False
    if not parking_enabled():
        return False
    if stuck:
        raise Blocked(STUCK, where)
    if report.attention:
        show("  Some fields on this page need you. Stopping here: finish this page and the rest of the "
             "application in the browser, then submit it yourself.")
        return True
    return False


def pause_reason(report, stuck: bool) -> str:
    return ("the page didn't change last time" if stuck else
            "some fields need you" if report.attention else "auto-advance is off")


def run_and_log(site: str, fill, page, link, *args, **kwargs) -> str:
    """Runs fill(page, link, ...) with the start and the outcome in the run log, under the name `site`."""
    run_log.log(site, "start", url=link)
    try:
        outcome = fill(page, link, *args, **kwargs)
    except Blocked:
        raise   # Blocked logs itself
    except Exception as e:
        run_log.log(site, "error", url=link, error=type(e).__name__, message=" ".join(str(e).split())[:200])
        raise
    run_log.log(site, "result", outcome=outcome, url=page.url)
    return outcome
