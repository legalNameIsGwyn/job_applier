"""Deals with popups that cover a page while the program is filling an application.

  - a popup you taught it     presses the button you chose (applying/sites/popup_list.py)
  - a cookie banner           presses reject or close, never accept
  - an unknown popup          you are at the keyboard: shows it and asks which button to press, and whether to remember it.
                              Otherwise it is left alone and named in the reason if the job is parked.

Sign-in boxes, bot checks and popups that hold a form are not touched.
"""

from urllib.parse import urlsplit

from applying.run.notify import ping
from applying.sites import popup_list
from console.colors import paint
from console.layout import INDENT, wrap
from runtime import run_log
from runtime.run_mode import full_auto, parking_enabled
from views import ui

COOKIE_BUTTONS = ("reject all", "reject all cookies", "decline all", "reject", "decline", "necessary only", "only necessary",
                  "use necessary cookies only", "essential only", "close")

# Finds the popup in the middle of the page and any cookie banner, and numbers their buttons (data-popup-button).
_FIND_JS = r"""
() => {
  const up = e => e.parentElement || (e.getRootNode() && e.getRootNode().host) || null;
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 5 && r.height > 5 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0'; };
  const deep = (root, want, out = []) => {
    for (const e of root.querySelectorAll('*')) { if (e.matches(want)) out.push(e); if (e.shadowRoot) deep(e.shadowRoot, want, out); }
    return out; };
  const all = (root, want) => [...deep(root, want), ...(root.shadowRoot ? deep(root.shadowRoot, want) : [])];
  const isPopup = e => e.tagName === 'DIALOG' || /^(alert)?dialog$/.test(e.getAttribute('role') || '') || e.getAttribute('aria-modal') === 'true'
    || getComputedStyle(e).position === 'fixed';
  const at = (x, y) => { let e = document.elementFromPoint(x, y);
    while (e && e.shadowRoot) { const inner = e.shadowRoot.elementFromPoint(x, y); if (!inner || inner === e) break; e = inner; }
    return e; };
  document.querySelectorAll('[data-popup-button]').forEach(e => e.removeAttribute('data-popup-button'));
  let n = 0;
  const read = (e, middle) => {
    const text = (e.innerText || '').replace(/\s+/g, ' ').trim();
    if (text.length < 8 || text.length > 1500) return null;
    if (/captcha|not a robot|verify (that )?you('| a)re (a )?human|security check/i.test(text)) return null;
    if (all(e, 'iframe').some(f => /captcha|challenge|turnstile/i.test(f.src || ''))) return null;
    const boxes = all(e, 'input, select, textarea').filter(vis).filter(b => !['checkbox', 'button', 'submit', 'hidden'].includes(b.type));
    if (boxes.length > 1 || boxes.some(b => b.type === 'password')) return null;
    const buttons = [];
    for (const b of all(e, 'button, [role=button], input[type=button], input[type=submit]')) {
      const name = (b.innerText || b.getAttribute('aria-label') || b.value || b.title || '').replace(/\s+/g, ' ').trim();
      if (!vis(b) || !name || buttons.some(o => o.name === name)) continue;
      b.setAttribute('data-popup-button', String(n));
      buttons.push({ id: String(n++), name });
    }
    return buttons.length && buttons.length <= 8 ? { text, buttons, middle } : null;
  };
  const found = [], seen = [];
  const popupAt = (x, y) => { let top = null;
    for (let e = at(x, y); e && e !== document.body && e !== document.documentElement; e = up(e)) if (isPopup(e)) top = e;
    return top; };
  const top = popupAt(innerWidth / 2, innerHeight / 2);
  if (top) { seen.push(top); const p = read(top, true); if (p) found.push(p); }
  const w = innerWidth, h = innerHeight;   // cookie banners sit along an edge or in a corner
  const edges = [[w / 2, h - 25], [w / 2, 25], [60, h - 60], [w - 60, h - 60]].map(([x, y]) => popupAt(x, y)).filter(Boolean);
  for (const e of [...edges, ...document.querySelectorAll('[id*=cookie i], [class*=cookie i], [id*=onetrust-banner i], [aria-label*=cookie i], [role=dialog]')]) {
    if (!vis(e) || seen.some(s => s.contains(e)) || !/cookie/i.test(e.innerText || '')) continue;
    let holder = false;
    for (let a = e; a && a !== document.body; a = up(a)) if (isPopup(a)) holder = true;
    const p = holder && read(e, false);
    if (p) { seen.push(e); found.push(p); }
  }
  return found;
}
"""

_gave_up: set[tuple[str, str]] = set()   # popups that stayed after the button was pressed, or that you said to leave


def find_popups(page) -> list[dict]:
    """Every popup showing: {"text", "buttons": [{"id", "name"}], "middle": it covers the middle of the page}."""
    try:
        return page.evaluate(_FIND_JS)
    except Exception:
        return []   # the page is loading


def choose_button(site: str, popup: dict) -> tuple[dict | None, str]:
    """(the button to press, why) for a popup the program knows how to answer, or (None, "")."""
    names = {popup_list.plain(b["name"]): b for b in popup["buttons"]}
    wanted = popup_list.button_for(site, popup["text"])
    if wanted:
        button = names.get(popup_list.plain(wanted))
        return (button, "your list") if button and not popup_list.NEVER_PRESS.search(button["name"]) else (None, "")
    if "cookie" in popup["text"].lower():
        return next(((names[name], "cookie banner") for name in COOKIE_BUTTONS if name in names), (None, ""))
    return None, ""


def _press(page, site: str, popup: dict, button: dict, why: str) -> None:
    try:
        page.locator(f'[data-popup-button="{button["id"]}"]').first.click(timeout=3000)
        page.wait_for_timeout(700)
        run_log.log("POPUP", "pressed", site=site, button=button["name"], why=why, text=popup["text"][:100])
        ui.note(f"Popup closed with \"{button['name']}\" ({why}).")
    except Exception as e:
        run_log.log("POPUP", "could not press", site=site, button=button["name"], error=type(e).__name__)
    if any(p["text"] == popup["text"] for p in find_popups(page)):
        _gave_up.add((site, popup["text"]))   # still there: don't press it again and again


def _ask_you(page, site: str, popup: dict, ask) -> None:
    buttons = [b for b in popup["buttons"] if not popup_list.NEVER_PRESS.search(b["name"])]
    ui.show()
    ui.show(INDENT + paint("? ", "gold", True) + paint("A popup is covering the page", "white", True) + paint(f"   ({site})", "gray"))
    ui.show(wrap(popup["text"][:400], INDENT + "  ", INDENT + "  "))
    for i, button in enumerate(buttons, 1):
        ui.show(INDENT + "  " + paint(f"{i:>2}.", "gray") + " " + button["name"])
    ping()
    reply = ask("  Number of the button to press (or close it yourself in the browser, then press Enter): ").strip()
    if not reply.isdigit() or not 1 <= int(reply) <= len(buttons):
        _gave_up.add((site, popup["text"]))
        run_log.log("POPUP", "left for you", site=site, text=popup["text"][:100])
        return
    button = buttons[int(reply) - 1]
    if ask(f"  Always press \"{button['name']}\" for this popup on {site}, also in --full-auto? (y/n): ").strip().lower().startswith("y"):
        try:
            popup_list.add(site, popup["text"], button["name"])
            ui.note("Remembered. See or remove it with:  python -m tools.popups")
        except (ValueError, OSError) as e:
            ui.note(f"(could not remember it: {e})")
    fresh = next((p for p in find_popups(page) if p["text"] == popup["text"]), None)   # the page may have changed meanwhile
    again = next((b for b in fresh["buttons"] if b["name"] == button["name"]), None) if fresh else None
    if again:
        _press(page, site, popup, again, "you chose it")


def clear_popups(page, ask=None) -> None:
    """Answer the popups on the page: the ones it knows, and the ones you are here to decide. Never raises for a popup."""
    site = urlsplit(page.url).netloc.lower()
    for _ in range(4):   # closing one can bring up the next
        waiting = [p for p in find_popups(page) if (site, p["text"]) not in _gave_up]
        for popup in waiting:
            button, why = choose_button(site, popup)
            if button:
                _press(page, site, popup, button, why)
                break
            if popup["middle"] and not full_auto() and not parking_enabled():
                if ask is None:
                    from applying.terminal import ask_you as ask
                _ask_you(page, site, popup, ask)
                break
        else:
            return


def popup_note(page) -> str:
    """"" or "; popup open: ..." for the reason a job is parked."""
    popup = next((p for p in find_popups(page) if p["middle"]), None)
    return f"; popup open: {popup['text'][:60]}" if popup else ""
