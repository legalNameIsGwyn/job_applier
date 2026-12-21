"""Reading a page after Submit: confirmed, a problem, or can't tell ("unverified"). Only decides; it never touches the browser."""

import re
from dataclasses import dataclass, field

from applying.park_reasons import SUBMIT_CAPTCHA, SUBMIT_CODE, SUBMIT_REJECTED

CONFIRMED, UNVERIFIED, PROBLEM = "confirmed", "unverified", "problem"
FORM_MIN_FIELDS = 3     # as many visible fields as this = the application form is still on the page

# Regular expressions, case-insensitive. Add the real wording of a confirmation page here when you see one.
CONFIRM_TEXT = (r"thank you for (applying|your (application|interest|submission))|thanks for applying"
                r"|application (has been |was |is )?(successfully )?(submitted|received|sent)"
                r"|(successfully|been) submitted your application|we('| ha)ve received your application"
                r"|your application (has been )?(submitted|received)|application complete")
CONFIRM_URL = r"/(confirmation|confirmed|thanks?|thank-you|thankyou|submitted|success|completed?)(/|\?|#|$)|[?&]confirmation"
CAPTCHA_TEXT = (r"verify (that )?you('| a)re (a )?human|i'?m not a robot|are you a robot|complete the (captcha|security check)"
                r"|unusual (activity|traffic)|select all (images|squares)")
CODE_TEXT = (r"(enter|type|input) (the |your )?(security|verification|confirmation) code"
             r"|(security|verification) code (was|has been) (sent|emailed)|we (sent|emailed) (you )?a (security |verification )?code")
ERROR_TEXT = (r"please (fix|correct|review|complete|fill)|\b(is|are) required\b|errors? (found|occurred|below)"
              r"|there (was|were) (a |an |\d+ )?(problem|errors?)|something went wrong|unable to submit"
              r"|could not (be )?submit|must be (completed|filled)|(can['’]?t|cannot|can not|must not) be (left )?(blank|empty)|\bis (invalid|not valid)\b")


@dataclass
class Signals:
    """What a page looks like at one moment, all frames together."""
    url: str = ""
    text: str = ""
    fields: int = 0         # visible form fields
    invalid: int = 0        # visible fields the page marks invalid (aria-invalid)
    code_inputs: int = 0    # visible one-time-code style inputs
    challenges: int = 0     # visible bot-check challenge frames


@dataclass
class Outcome:
    status: str                       # confirmed | unverified | problem
    reason: str = ""                  # for a problem: one of the SUBMIT_* words in applying/park_reasons.py
    detail: str = ""                  # one sentence, for the log, the fill report and the sheet notes
    signals: list = field(default_factory=list)   # short names of what was seen, for the log


def _count(pattern: str, text: str) -> int:
    return len(re.findall(pattern, text or "", re.IGNORECASE))


def classify(now: Signals, before: Signals) -> Outcome:
    """Decide from two snapshots (after and before the click). Pure: no browser, nothing saved."""
    seen = []
    new_captcha = now.challenges > before.challenges or _count(CAPTCHA_TEXT, now.text) > _count(CAPTCHA_TEXT, before.text)
    new_code = now.code_inputs > before.code_inputs or _count(CODE_TEXT, now.text) > _count(CODE_TEXT, before.text)
    new_errors = now.invalid > before.invalid or _count(ERROR_TEXT, now.text) > _count(ERROR_TEXT, before.text)
    new_confirm = _count(CONFIRM_TEXT, now.text) > _count(CONFIRM_TEXT, before.text)
    url_confirm = now.url != before.url and bool(re.search(CONFIRM_URL, now.url, re.IGNORECASE))
    form_gone = now.fields < FORM_MIN_FIELDS

    if new_captcha:
        return Outcome(PROBLEM, SUBMIT_CAPTCHA, "A bot check appeared after Submit. The application was most likely not sent.", ["bot check"])
    if new_code:
        return Outcome(PROBLEM, SUBMIT_CODE, "The site wants a code it sent by email before the application counts. Not finished.", ["security code"])
    if new_errors and not (form_gone and (new_confirm or url_confirm)):
        return Outcome(PROBLEM, SUBMIT_REJECTED, "The site showed an error after Submit. The application was most likely not sent.",
                       ["errors on the page"])

    if new_confirm:
        seen.append("confirmation wording")
    if url_confirm:
        seen.append("confirmation address")
    if form_gone:
        seen.append("form gone")
    if form_gone and (new_confirm or url_confirm):
        return Outcome(CONFIRMED, "", "The form is gone and the page says the application was received.", seen)
    if new_confirm:
        return Outcome(UNVERIFIED, "", "Confirmation wording appeared, but the form is still on the page: check it.", seen)
    if form_gone:
        return Outcome(UNVERIFIED, "", "The form is gone, but nothing on the page says the application was received: check it.", seen)
    return Outcome(UNVERIFIED, "", "Nothing on the page changed in a way that confirms the application: check it.", seen)
