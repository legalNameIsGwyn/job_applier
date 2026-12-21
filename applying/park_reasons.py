"""When a job needs you: the Blocked signal and the one place that decides "park it or ask you".

The fillers (workday.py, generic_site.py, standard_form.py) reach spots where they cannot go on without you:
no Apply button, a sign-in page, a form they can't find, a required question with no answer. At each
spot they call  stop_or_ask(...)  instead of  ask(...):

    parking on   (a normal run)        raises Blocked(reason). apply.py catches it, parks the job
                                       on the saved list, closes its page and moves on.
    parking off  (apply.py --parked, you are present)
                                       asks you in the terminal, like before.

Whether parking is on is decided once per run by set_parking(). If nobody calls it, PARK_BLOCKED in
config/apply_settings.py decides. The tool never tries to solve or get around a bot check: it parks.
"""

from applying.run.notify import ping
from runtime.run_log import log as _log
from runtime.run_mode import parking_enabled

# Why a job was blocked. The value is what is stored and shown, so keep these short and stable.
NO_APPLY_BUTTON = "no Apply button found"
BOT_CHECK = "bot or human check"
SIGN_IN = "sign-in needed"
NO_FORM = "application form not found"
NO_CONTINUE = "Continue button not found"
UNKNOWN_QUESTION = "unknown required question"
PAGE_ERRORS = "the site reported errors on a page"
STUCK = "the page did not change"
PAGE_CLOSED = "page says the posting is closed"
FIELDS_NEED_YOU = "fields need you"
FILLER_STOPPED = "the form filler stopped early"
FILL_ERROR = "error while filling"
SUBMIT_NO_BUTTON = "Submit button not found"
SUBMIT_CAPTCHA = "bot check after Submit"
SUBMIT_CODE = "security code needed to finish"
SUBMIT_REJECTED = "the site rejected the submission"
SUBMIT_UNCONFIRMED = "no confirmation after Submit"
BY_HAND = "you send it yourself"   # you chose to (a site that stops bots, say): never opened again, Discord hands it over like a sign-in job
BOT_SITE = "the site stops bots"   # not opened: this site showed a bot check before, or you sent one of its jobs yourself (db/sign_in_sites.py)
STOPS_BOTS = (BOT_CHECK, SUBMIT_CAPTCHA, BY_HAND)   # what makes a job yours to send, and its site one that stops bots
TRY_AGAIN = (SUBMIT_REJECTED, SUBMIT_UNCONFIRMED)   # the form may still be there: it can be fixed and sent again


class Blocked(Exception):
    """The job can't go on without you. `reason` is one of the constants above; `detail` adds specifics
    (for example the text of the question that had no answer). `questions` is everything on the filled pages that
    needs you (applying.report.open_questions); it is saved with the parked job."""

    def __init__(self, reason: str, detail: str = "", questions: list | None = None):
        self.reason = reason
        self.detail = detail
        self.questions = questions or []
        _log("BLOCKED", reason, detail=detail or None)
        super().__init__(f"{reason}: {detail}" if detail else reason)

    def __str__(self) -> str:
        return f"{self.reason}: {self.detail}" if self.detail else self.reason


class NoAnswer(Blocked):
    """You were asked for help, and the time was up."""


class SentByYou(Exception):
    """You finished and submitted the application yourself while the filler was waiting for you."""


_asker = None    # asker(report, answerer): shows you a page's questions while the browser stays open. True = fill that page again
_helper = None   # helper(reason, detail, sent): asks you for help and waits (remote/send_one.py); None = nobody to ask


def set_helper(helper, asker=None) -> None:
    global _helper, _asker
    _helper, _asker = helper, asker


def can_help() -> bool:
    return _helper is not None


def get_help(reason: str, detail: str = "", sent: bool = False) -> None:
    """Ask you to fix something in the browser and wait. Returns when you say go on. Raises Blocked when you stop or don't
    answer (then it is a NoAnswer), SentByYou when you sent the application yourself. sent=True: Submit was already pressed."""
    _log("HELP", reason, detail=detail or None)
    if not _helper(reason, detail, sent):
        raise Blocked(reason, detail)


def stop_for_questions(report, answerer) -> bool:
    """After a page was filled: raise Blocked when it has required questions nothing could answer, naming all of them.
    (fill_form only collects them in a run that parks jobs; when you are present you were asked.)
    When a form is filled from Discord you are asked there first, with the page still open: True = you answered, fill it again."""
    if _asker is not None and _asker(report, answerer):
        report.settle()
        return True
    if report.questions:
        raise Blocked(UNKNOWN_QUESTION, "; ".join(" ".join(q["label"].split())[:120] for q in report.questions)[:400])
    return False


def stop_or_ask(reason: str, prompt: str, ask, detail: str = "") -> str:
    """At a spot that needs you: raise Blocked when parking, otherwise beep, show `prompt` through `ask` and
    return your reply."""
    if can_help():
        get_help(reason, detail)
        return ""
    if parking_enabled():
        raise Blocked(reason, detail)
    ping()   # sign-in, no Apply button, no form found...: the run is waiting for you
    return ask(prompt)
