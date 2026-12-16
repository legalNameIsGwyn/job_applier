"""What happened after Submit was clicked: confirmed, unverified or a problem. It never clicks anything.

The submit engine (a later phase) takes a snapshot of the page BEFORE it clicks Submit, clicks, and then calls
await_outcome(). This module only looks at the page and decides:

    confirmed    the application form is gone AND the page says the application was received (or its address is a
                 confirmation address that was not the address before the click). Only this becomes "applied".
    unverified   the page changed (or didn't) but nothing clearly says it was received. The job is recorded as
                 "submitted-unverified" and shown under NEEDS YOU, so you check it.
    problem      the application was most likely NOT sent: a visible bot check, a page that wants a security code
                 sent by email, or the site's own error messages. `reason` is one of the SUBMIT_* words in
                 applying/blocked.py, so the job can be parked with it.

Problem wording only counts when it is NEW: it is compared with the snapshot taken before the click, so a legend such
as "* required field" that was on the form all along is never a problem. The wording below is general wording of
confirmation pages, NOT copied from real Greenhouse, Lever or Ashby pages. Every submit saves the page text and a
screenshot (save_evidence), so you can see what a real page said and add its wording to CONFIRM_TEXT.

Self-test (no browser needed):  python -m applying.confirmation
"""

import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from applying.blocked import SUBMIT_CAPTCHA, SUBMIT_CODE, SUBMIT_REJECTED
from runtime import run_log

CONFIRMED, UNVERIFIED, PROBLEM = "confirmed", "unverified", "problem"
FORM_MIN_FIELDS = 3     # as many visible fields as this = the application form is still on the page
TEXT_CHARS = 20000      # how much of a page's visible text is read
SAVED_CHARS = 6000      # how much of it goes into the saved evidence file

# ------------------------------------------------------------------------- wording (edit freely)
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
              r"|could not (be )?submit|must be (completed|filled)")

# Read from every frame of the page (Greenhouse, for one, embeds its form in an iframe).
SIGNALS_JS = r"""
() => {
  const vis = el => {
    if (el.checkVisibility) return el.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && el.getBoundingClientRect().right > 0;
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && r.right > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const SKIP = ['hidden', 'submit', 'button', 'image', 'reset'];
  const fields = [...document.querySelectorAll('input, select, textarea')]
    .filter(e => !SKIP.includes((e.type || '').toLowerCase()) && vis(e)).length;
  const invalid = [...document.querySelectorAll('[aria-invalid="true"]')].filter(vis).length;
  const code = [...document.querySelectorAll('input')].filter(e => vis(e) &&
    (e.autocomplete === 'one-time-code' ||
     /security[_ -]?code|verification[_ -]?code|one[_ -]?time|otp/i.test((e.name || '') + ' ' + (e.id || '') + ' ' + (e.getAttribute('aria-label') || '')))).length;
  const challenge = [...document.querySelectorAll('iframe')].filter(f => vis(f) &&
    (/recaptcha\/(api2|enterprise)\/bframe/i.test(f.src || '') || (/hcaptcha\.com/i.test(f.src || '') && /challenge/i.test(f.title || '')))).length;
  return { text: (document.body ? document.body.innerText : '').slice(0, 20000), fields, invalid, code, challenge };
}
"""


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
    reason: str = ""                  # for a problem: one of the SUBMIT_* words in applying/blocked.py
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


# ------------------------------------------------------------------------------------- the page
def snapshot(page) -> Signals:
    """Read the page (every frame) now. The submit engine calls this right BEFORE clicking Submit."""
    total = Signals(url=getattr(page, "url", "") or "")
    texts = []
    for frame in page.frames:
        try:
            part = frame.evaluate(SIGNALS_JS)
        except Exception:
            continue    # a frame that is gone or still loading says nothing
        texts.append(part.get("text", ""))
        total.fields += int(part.get("fields", 0))
        total.invalid += int(part.get("invalid", 0))
        total.code_inputs += int(part.get("code", 0))
        total.challenges += int(part.get("challenge", 0))
    total.text = "\n".join(texts)[:TEXT_CHARS]
    return total


def await_outcome(page, before: Signals, wait_seconds: float = 20.0, poll_seconds: float = 1.0,
                  sleep=time.sleep, clock=time.monotonic) -> tuple[Outcome, Signals]:
    """After Submit was clicked: look every poll_seconds until the page is confirmed or has a problem, or the time is
    up. Returns (outcome, the last snapshot). Running out of time is "unverified", never "confirmed"."""
    deadline = clock() + max(wait_seconds, 0)
    while True:
        now = snapshot(page)
        outcome = classify(now, before)
        if outcome.status != UNVERIFIED or clock() >= deadline:
            run_log.log("SUBMIT", "outcome", status=outcome.status, reason=outcome.reason or None, detail=outcome.detail,
                       seen=", ".join(outcome.signals) or None, url=now.url)
            return outcome, now
        sleep(poll_seconds)


def save_evidence(folder: Path, page, now: Signals, outcome: Outcome, when: datetime | None = None) -> list[Path]:
    """Save what the page looked like after Submit into the job's application folder: a text file (always) and a
    screenshot (if the browser allows). Returns the files written. Never raises. Private: the folder is git-ignored."""
    when = when or datetime.now()
    stem = Path(folder) / f"submit_{when:%Y-%m-%d_%H%M%S}"
    saved = []
    try:
        Path(folder).mkdir(parents=True, exist_ok=True)
        head = [f"Time:    {when:%Y-%m-%d %H:%M:%S}", f"Address: {now.url}", f"Outcome: {outcome.status}"
                + (f" ({outcome.reason})" if outcome.reason else ""), f"Why:     {outcome.detail}",
                f"Seen:    {', '.join(outcome.signals) or 'nothing recognised'}", "", "---- visible text ----"]
        text_file = stem.with_suffix(".txt")
        text_file.write_text("\n".join(head) + "\n" + now.text[:SAVED_CHARS] + "\n", encoding="utf-8")
        saved.append(text_file)
    except OSError as e:
        run_log.log("SUBMIT", "evidence text not saved", error=type(e).__name__)
    try:
        picture = stem.with_suffix(".png")
        page.screenshot(path=str(picture), timeout=8000)
        saved.append(picture)
    except Exception as e:
        run_log.log("SUBMIT", "screenshot not saved", error=type(e).__name__)
    run_log.log("SUBMIT", "evidence saved", files=", ".join(p.name for p in saved) or None)
    return saved


# --------------------------------------------------------------------------------------- self-test
def _selftest() -> None:
    form = Signals(url="https://jobs.example.com/apply", text="First name\nResume\n* indicates a required field\nSubmit application", fields=9)

    def after(**kw) -> Signals:
        return Signals(**{**form.__dict__, **kw})

    def check(label, outcome, status, reason=""):
        assert outcome.status == status and outcome.reason == reason, (label, outcome)
        print(f"ok  {label}: {outcome.status}" + (f" ({outcome.reason})" if outcome.reason else ""))

    check("thank-you page", classify(after(url="https://jobs.example.com/apply/thanks", text="Thank you for applying! We have received your application.", fields=0), form), CONFIRMED)
    check("confirmation address only", classify(after(url="https://x.example.com/confirmation?for=1", text="Done", fields=0), form), CONFIRMED)
    check("wording but form still there", classify(after(text=form.text + "\nThank you for applying"), form), UNVERIFIED)
    check("form gone, no wording", classify(after(text="Loading", fields=0), form), UNVERIFIED)
    check("nothing changed", classify(after(), form), UNVERIFIED)
    check("old legend is not an error", classify(after(text=form.text + "\n* indicates a required field"), form), UNVERIFIED)
    check("new error text", classify(after(text=form.text + "\nFirst name is required"), form), PROBLEM, SUBMIT_REJECTED)
    check("invalid fields", classify(after(invalid=2), form), PROBLEM, SUBMIT_REJECTED)
    check("bot check frame", classify(after(challenges=1), form), PROBLEM, SUBMIT_CAPTCHA)
    check("bot check words", classify(after(text=form.text + "\nPlease verify you are human"), form), PROBLEM, SUBMIT_CAPTCHA)
    check("security code page", classify(after(text="Enter the security code we emailed you", fields=1, code_inputs=1), form), PROBLEM, SUBMIT_CODE)
    check("bot badge that was there all along", classify(after(challenges=1), after(challenges=1)), UNVERIFIED)

    class FakeFrame:
        def __init__(self, data): self.data = data
        def evaluate(self, _js): return self.data

    class FakePage:
        def __init__(self, frames, url): self.frames, self.url = frames, url
        def screenshot(self, path, timeout=0): Path(path).write_bytes(b"png")

    page = FakePage([FakeFrame({"text": "Thank you for applying", "fields": 0, "invalid": 0, "code": 0, "challenge": 0}),
                     FakeFrame({"text": "", "fields": 0, "invalid": 0, "code": 0, "challenge": 0})], "https://x.example.com/thanks")
    ticks = iter(range(100))
    outcome, now = await_outcome(page, form, wait_seconds=5, sleep=lambda s: None, clock=lambda: next(ticks))
    check("await_outcome sees the thank-you page", outcome, CONFIRMED)
    stuck = FakePage([FakeFrame({"text": form.text, "fields": 9, "invalid": 0, "code": 0, "challenge": 0})], form.url)
    ticks = iter(range(100))
    outcome, now = await_outcome(stuck, form, wait_seconds=3, sleep=lambda s: None, clock=lambda: next(ticks))
    check("await_outcome gives up as unverified", outcome, UNVERIFIED)
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        files = save_evidence(Path(folder), page, now, outcome, when=datetime(2026, 12, 5, 13, 0, 0))
        assert [f.name for f in files] == ["submit_2026-12-05_130000.txt", "submit_2026-12-05_130000.png"], files
        assert "Outcome: unverified" in files[0].read_text(encoding="utf-8")
        print("ok  evidence files:", ", ".join(f.name for f in files))
    print("all checks passed")


if __name__ == "__main__":
    _selftest()
