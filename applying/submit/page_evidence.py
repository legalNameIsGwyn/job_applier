"""What happened after Submit was clicked: confirmed, unverified or a problem. It never clicks anything.

The submit engine (a later phase) takes a snapshot of the page BEFORE it clicks Submit, clicks, and then calls
await_outcome(). This module only looks at the page and decides:

    confirmed    the application form is gone AND the page says the application was received (or its address is a
                 confirmation address that was not the address before the click). Only this becomes "applied".
    unverified   the page changed (or didn't) but nothing clearly says it was received. The job is recorded as
                 "submitted-unverified" and shown under NEEDS YOU, so you check it.
    problem      the application was most likely NOT sent: a visible bot check, a page that wants a security code
                 sent by email, or the site's own error messages. `reason` is one of the SUBMIT_* words in
                 applying/park_reasons.py, so the job can be parked with it.

Problem wording only counts when it is NEW: it is compared with the snapshot taken before the click, so a legend such
as "* required field" that was on the form all along is never a problem. The wording below is general wording of
confirmation pages, NOT copied from real Greenhouse, Lever or Ashby pages. Every submit saves the page text and a
screenshot (save_evidence), so you can see what a real page said and add its wording to CONFIRM_TEXT.

Checks (no browser needed):  python -m tests.submit_outcome
"""

import time
from datetime import datetime
from pathlib import Path

from applying.submit.classify_outcome import classify, Outcome, Signals, UNVERIFIED
from runtime import run_log

TEXT_CHARS = 20000      # how much of a page's visible text is read
SAVED_CHARS = 6000      # how much of it goes into the saved evidence file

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
