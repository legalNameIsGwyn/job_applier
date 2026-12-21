"""The page some sites show before the form: only your email address, and a button to go on.

It types your email and presses that button. What comes after is handled like any page: a form is filled, a password means the
job needs a sign-in, and a code from your email is yours to type. It leaves boxes for job alerts and newsletters alone, never
presses a button that makes an account, and never ticks a box you have to agree to.
"""

import re

from applying.park_reasons import stop_or_ask, SUBMIT_CODE
from applying.sites.steps import body_text
from applying.submit.classify_outcome import CODE_TEXT
from runtime import run_log

GO_ON = re.compile(r"^\W*(next( step)?|continue( (with|using) (e-?mail|this e-?mail)| to application| application| applying)?|proceed|go|start( application| applying)?|"
                   r"begin( application)?|get started|apply( now)?|sign ?in|log ?in|submit)\W*$", re.I)
WAIT_MS = 8000
CODE_BOX = re.compile(CODE_TEXT + r"|\bone[- ]time (code|passcode|password)|\b(enter|type) the (\d[- ]digit )?(code|pin)\b", re.I)

FIND_JS = r"""
(goOn) => {
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const txt = e => (e.innerText || e.value || e.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim();
  document.querySelectorAll('[data-email-step]').forEach(e => e.removeAttribute('data-email-step'));
  const labels = c => [c.type, c.name, c.id, c.placeholder, c.autocomplete, c.getAttribute('aria-label'), ...[...(c.labels || [])].map(txt)].join(' ');
  const search = c => c.type === 'search' || c.closest('[role=search], header, nav, footer') || /search|keyword|location/i.test(labels(c));
  const all = [...document.querySelectorAll('input, select, textarea')].filter(vis);
  if (all.some(c => c.type === 'password')) return '';
  const boxes = all.filter(c => !['hidden', 'submit', 'button', 'image', 'reset', 'checkbox', 'radio'].includes(c.type) && !c.disabled && !search(c));
  if (boxes.length !== 1 || boxes[0].tagName !== 'INPUT' || boxes[0].readOnly || !/e-?mail/i.test(labels(boxes[0]))) return '';
  const box = boxes[0], pattern = new RegExp(goOn, 'i');
  let part = box.parentElement, buttons = [];
  for (; part; part = part.parentElement) {
    buttons = [...part.querySelectorAll('button, input[type=submit], input[type=button], [role=button]')].filter(b => vis(b));
    if (buttons.length) break;
  }
  if (!part) return '';
  const around = [part, part.parentElement].filter(e => e && e !== document.body).map(e => txt(e).slice(0, 400)).join(' ') + ' ' + labels(box);
  if (/job alert|\balerts?\b|newsletter|subscri|similar jobs|talent (community|network)|notify me|stay (connected|in touch)|refer a|a friend|share this|forgot|reset (your|my) password/i.test(around)) return '';
  const agree = [...document.querySelectorAll('input[type=checkbox]')].filter(c => !c.checked && !search(c)
    && (c.required || c.getAttribute('aria-required') === 'true' || /agree|consent|terms|privacy|acknowledge/i.test(labels(c))));
  const press = buttons.filter(b => pattern.test(txt(b)));
  box.setAttribute('data-email-step', 'box');
  if (press.length !== 1 || agree.length) return 'fill';
  press[0].setAttribute('data-email-step', 'go');
  return 'go';
}
"""


def email_step(page) -> tuple[object | None, str]:
    """(frame, "go" or "fill") when the page asks for nothing but your email. "fill": the button is for you to press. (None, "") otherwise."""
    for frame in page.frames:
        try:
            found = frame.evaluate(FIND_JS, GO_ON.pattern)
        except Exception:   # a frame that went away
            continue
        if found:
            return frame, found
    return None, ""


def pass_email_step(page, email: str, ask) -> bool:
    """Type your email where that is all the page wants, and go on. True = the page moved on."""
    frame, what = email_step(page)
    if frame is None or not email:
        return False
    frame.locator('[data-email-step="box"]').fill(email, timeout=5000)
    run_log.log("GENERIC", "email step filled", url=page.url.split("?")[0], pressed=what == "go")
    if what != "go":
        return False
    before = page.url, body_text(page)
    button = frame.locator('[data-email-step="go"]')
    page.wait_for_timeout(300)   # some only switch the button on after you typed
    button.click(timeout=5000)
    waited = 0
    while waited < WAIT_MS and email_step(page)[0] is not None:
        page.wait_for_timeout(400)
        waited += 400
    moved = email_step(page)[0] is None
    page.wait_for_timeout(800)
    text = body_text(page)
    if moved and CODE_BOX.search(text) and not CODE_BOX.search(before[1]):
        stop_or_ask(SUBMIT_CODE, "\n  The site sent a code to your email. Type it in the browser window, go on to the form, then press Enter here: ", ask,
                    detail="it was sent to your email. Type it in the browser window and go on to the form")
    return moved
