"""A page where the site stops bots before there is any form: Cloudflare's "Just a moment", an "Access denied" page, a CAPTCHA in
place of the form. The tool never tries to solve or get around one (applying/park_reasons.py). It waits a few seconds for a check
that clears by itself, then parks the job as a bot check (or asks you, when you are there), instead of calling it "form not found".
The site's other jobs then go to you without being opened (db/sign_in_sites.py).

Only asked where no form was found, so a small CAPTCHA box inside a real form never counts.
"""

from urllib.parse import urlsplit

from applying.park_reasons import BOT_CHECK, stop_or_ask
from runtime import run_log

WAIT_MS = 12000   # Cloudflare's "Just a moment" usually goes by itself within a few seconds

WALL_JS = r"""() => {
  const title = (document.title || '').trim();
  const text = ((document.body && document.body.innerText) || '').slice(0, 6000);
  const frames = [...document.querySelectorAll('iframe')];
  const src = f => f.src || '';
  const big = e => { const r = e.getBoundingClientRect(); return r.width > 100 && r.height > 60; };
  if (frames.some(f => /challenges\.cloudflare\.com|turnstile/i.test(src(f))) || document.querySelector('#challenge-form, #challenge-stage, #cf-challenge-running, .cf-browser-verification'))
    return 'a Cloudflare check';
  if (frames.some(f => /captcha-delivery\.com/i.test(src(f)))) return 'a DataDome check';
  if (document.querySelector('#px-captcha') || /press (&|and) hold/i.test(text)) return 'a "press and hold" check';
  if (/^(just a moment|attention required|access denied|pardon our interruption|request unsuccessful|are you a (robot|human)|security check|one more step|human verification|bot check)/i.test(title))
    return '"' + title.slice(0, 60) + '"';
  if (/verify (that )?you('| a)re (a )?human|checking (if the site connection is secure|your browser)|you have been blocked|unusual traffic from your|not a robot|access to this page has been denied|automated (access|queries)|enable javascript and cookies to continue|why have i been blocked/i.test(text))
    return 'a page that checks for bots';
  if (frames.some(f => /recaptcha|hcaptcha/i.test(src(f)) && big(f))) return 'a CAPTCHA';
  return null;
}"""


def bot_wall(page) -> str | None:
    """What stops the bot on this page ("a Cloudflare check", ...), or None."""
    try:
        return page.evaluate(WALL_JS)
    except Exception:
        return None


def stop_at_wall(page, ask, wait_ms: int | None = None) -> str | None:
    """Where no form was found. None: no bot check. "cleared": there was one and it went by itself, look for the form again.
    Otherwise parks the job as a bot check (Blocked) or asks you: "go" when you got past it in the window, "stop" when you said stop."""
    wall, waited, wait_ms = bot_wall(page), 0, WAIT_MS if wait_ms is None else wait_ms
    if not wall:
        return None
    while wall and waited < wait_ms:
        page.wait_for_timeout(1000)
        waited += 1000
        wall = bot_wall(page)
    if not wall:
        run_log.log("FORM", "bot check went by itself", url=page.url, waited_ms=waited)
        return "cleared"
    run_log.log("FORM", "bot check", url=page.url, kind=wall)
    reply = stop_or_ask(BOT_CHECK, f"\n  The site shows {wall} instead of the form. I don't solve those. Get past it in the browser window "
                        "if you like, then press Enter (q = stop): ", ask, detail=f"{urlsplit(page.url).netloc}: {wall}")
    return "stop" if reply.strip().lower().startswith("q") else "go"
