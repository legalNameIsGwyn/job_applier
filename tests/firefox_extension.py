"""Fills made-up forms with the extension in a hidden Firefox. Run it:  python -m tests.firefox_extension

It uses the Firefox you have installed, with an empty profile of its own: yours isn't touched. Stop the helper first
(python -m tools.autofill), because this check listens in its place. The answers are made up and nothing is sent anywhere.
"""

import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from autofill.plan import make_plan
from autofill.server import Helper
from config.settings import PROJECT_DIR
from tests.form_filling import RESUME

FIREFOX = ("firefox", r"C:\Program Files\Mozilla Firefox\firefox.exe", r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe")
ADDON = "autofill@hanapply.local"
KEY = "a-key-only-for-this-check"
JOB = {"title": "Tester", "company": "Acme", "job_url": "https://x.example/1"}

FORM = """<!DOCTYPE html><title>form</title><form onsubmit="window.sent = true; return false">
<label for=n>Full Name *</label><input id=n>
<label for=e>Email *</label><input id=e>
<label for=p>Phone Number *</label><input id=p value="+1">
<label for=z>Zip code</label><input id=z>
<label for=c>Country *</label><select id=c><option value="">Select...</option><option>Canada</option><option>United States</option></select>
<fieldset><legend>Are you legally authorized to work in the U.S.? *</legend>
  <label><input type=radio name=w value=y>Yes</label><label><input type=radio name=w value=n>No</label></fieldset>
<div id=more></div>
<div><label>Will you require sponsorship? *</label><div><button type=button aria-pressed=false>Yes</button><button type=button aria-pressed=false>No</button>
  <input type=checkbox style="opacity:0" tabindex=-1></div></div>
<label for=q>What is your favorite color? *</label><input id=q>
<label for=s>City *</label><input id=s>
<label><input type=checkbox id=t required> I certify that this is true</label>
<button id=send>Submit</button></form>
<script>
  // Like a site built with React: it keeps its own copy of the value and ignores an event that brings nothing new.
  const box = document.getElementById('n'), own = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
  let known = ''; window.state = '';
  Object.defineProperty(box, 'value', { configurable: true, get() { return own.get.call(this); }, set(v) { known = v; own.set.call(this, v); } });
  box.addEventListener('input', () => { const v = own.get.call(box); if (v !== known) { known = v; window.state = v; } });
  document.querySelectorAll('button[aria-pressed]').forEach(b => b.onclick = () =>
    document.querySelectorAll('button[aria-pressed]').forEach(x => x.setAttribute('aria-pressed', x === b)));
  // This box never keeps what is typed, and a question appears after another one is answered.
  document.getElementById('s').addEventListener('change', e => { e.target.value = ''; });
  document.querySelector('[value=y]').addEventListener('change', () => {
    document.getElementById('more').innerHTML = '<label for=l>Last Name *</label><input id=l>'; });
</script>"""
# Dropdowns as sites draw them themselves: one that opens only when it has the focus (react-select), one that finds towns while you
# type, a button (Workday) whose choices depend on the country, and a list that is always on the page. Then your jobs.
LISTS = """<!DOCTYPE html><title>lists</title><style>.control { border: 1px solid; width: 300px } .control input { width: 4px; border: 0 }</style>
<ul role=listbox><li role=option>Always here</li></ul>
<label for=country>Country *</label><div class=control><div class=select__single-value></div><input id=country role=combobox></div><div id=m1></div>
<label for=town>City *</label><div class=control><div class=select__single-value></div><input id=town role=combobox></div><div id=m2></div>
<label for=state>State *</label><button type=button id=state aria-haspopup=listbox aria-expanded=false>Select One</button><div id=m3></div>
<label for=odd>What is your favorite color? *</label><div class=control><div class=select__single-value></div><input id=odd role=combobox></div><div id=m4></div>
<label for=hidden>Where are you located?</label><div class=control><input id=hidden role=combobox></div>
<div id=jobs></div><button type=button id=add>Add Work Experience</button><button type=button id=other>Add Education</button>
<script>
  const $ = id => document.getElementById(id); window.opened = [];
  const draw = (menu, options, chosen) => { menu.innerHTML = '';
    const list = menu.appendChild(document.createElement('div')); list.className = 'select__menu-list'; list.setAttribute('role', 'listbox');
    for (const o of options) { const e = list.appendChild(document.createElement('div')); e.setAttribute('role', 'option'); e.textContent = o; e.onclick = () => { menu.innerHTML = ''; chosen(o); }; } };
  const select = (id, menu, choices) => { const input = $(id), box = input.parentElement; let focused = false, pressed = false;
    const show = () => draw(menu, choices(input.value), o => { box.firstChild.textContent = o; input.value = ''; window['chosen_' + id] = o; });
    input.onfocus = () => { focused = true; if (pressed) { window.opened.push(id); show(); } };
    box.onmousedown = () => { pressed = true; if (focused) { window.opened.push(id); show(); } else input.focus(); };
    input.oninput = () => setTimeout(show, 300);
    input.onblur = () => { focused = pressed = false; input.value = ''; menu.innerHTML = ''; }; };
  const many = [...Array(300).keys()].map(n => 'Country ' + n).concat('United States');
  select('country', $('m1'), typed => many.filter(c => c.toLowerCase().includes(typed.toLowerCase())).slice(0, 50));
  select('town', $('m2'), typed => typed ? ['Norfolk, England, United Kingdom', 'Norfolk, Virginia, United States'].filter(t => t.startsWith(typed)) : []);
  select('odd', $('m4'), () => ['Red', 'Blue']);
  select('hidden', $('m4'), () => ['Never']);
  $('state').onclick = () => { const open = $('state').getAttribute('aria-expanded') === 'true'; $('state').setAttribute('aria-expanded', !open);
    if (open || !window.chosen_country) return void ($('m3').innerHTML = '');
    draw($('m3'), ['Texas', 'Virginia'], o => { $('state').textContent = o; $('state').setAttribute('aria-expanded', false); }); };
  let jobs = 0; const add = () => { jobs++; $('jobs').insertAdjacentHTML('beforeend', `<div><label for=c${jobs}>Company *</label><input id=c${jobs}>
    <label for=t${jobs}>Job Title *</label><input id=t${jobs}><label for=s${jobs}>Start date *</label><input id=s${jobs}></div>`); };
  add(); $('add').onclick = () => setTimeout(add, 200); $('other').onclick = () => { window.wrong = true; };
</script>"""
WORKED = dict(RESUME, experience=[dict(company="Beta", role="Cook", years="01/2022 - 03/2023"), dict(company="Gamma", role="Clerk", years="05/2020 - 12/2021")])
# The site reads the resume and builds the form again, and takes the letter as text. The second page doesn't say which job it is.
POSTING = '<script type="application/ld+json">{"@type": "JobPosting", "title": "Tester"}</script>'
DOCUMENTS = """<!DOCTYPE html><title>documents</title>POSTING<h1>Tester</h1><div id=form></div>
<script>
  const form = document.getElementById('form'); let kept = '';
  const draw = () => { form.innerHTML = `<label for=r>Resume/CV *</label><input type=file id=r accept=".pdf,.docx"><span>${kept}</span>
    <label for=n>Full Name *</label><input id=n><label for=l>Cover letter</label><textarea id=l></textarea>
    <label for=t>Transcript *</label><input type=file id=t>`;
    document.getElementById('r').onchange = async e => { const file = e.target.files[0]; kept = file.name; window.got = await file.text(); setTimeout(draw, 300); }; };
  draw();
</script>"""
FILES = {"resume": dict(name="Jane_Doe_Resume.docx", data=base64.b64encode(b"the resume").decode()), "letter": dict(name="Letter.docx", data="", text="Dear team")}
LONG = """<!DOCTYPE html><title>long</title>
<label for=why>Why do you want to work here? *</label><textarea id=why></textarea>
<label for=own>What are you proud of? *</label><textarea id=own></textarea>
<label for=no>Describe a failure. *</label><textarea id=no></textarea>
<label for=color>What is your favorite color? *</label><input id=color>
<fieldset><legend>Do you like tea? *</legend><label><input type=radio name=t>Yes</label><label><input type=radio name=t id=no_tea>No</label></fieldset>"""
PAGES = {
    "/long": LONG,
    "/documents": DOCUMENTS.replace("POSTING", POSTING),
    "/unknown": DOCUMENTS.replace("POSTING", ""),
    "/lists": LISTS,
    "/form": FORM,
    "/inside": '<title>inside</title><label for=x>Search</label><input id=x><iframe src="http://localhost:PORT/form" width=900 height=700></iframe>',
    "/signin": "<title>signin</title><label for=u>Email *</label><input id=u><label for=w>Password *</label><input id=w type=password>",
    "/nothing": "<title>nothing</title><p>A job description</p>",
}


class Pages(BaseHTTPRequestHandler):
    def log_message(self, *_args) -> None:
        pass

    def do_GET(self) -> None:
        body = PAGES.get(self.path, "").replace("PORT", str(self.server.server_address[1])).encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Firefox:
    """Just enough of Marionette, Firefox's own remote control, for this check."""

    def __init__(self, folder: str):
        path = next((p for p in map(shutil.which, FIREFOX) if p), None)
        if not path:
            sys.exit("Firefox isn't installed where this check looks for it.")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        (Path(folder) / "user.js").write_text(f'user_pref("marionette.port", {port});\nuser_pref("app.update.enabled", false);\n'
                                              'user_pref("datareporting.policy.dataSubmissionEnabled", false);\n', encoding="utf-8")
        self.program = subprocess.Popen([path, "-marionette", "-headless", "-no-remote", "-profile", folder],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        env={**os.environ, "MOZ_REMOTE_ALLOW_SYSTEM_ACCESS": "1"})
        self.number = 0
        for _ in range(120):
            try:
                self.line = socket.create_connection(("127.0.0.1", port), timeout=30)
                break
            except OSError:
                time.sleep(0.25)
        else:
            raise RuntimeError("Firefox did not start")
        self._read()
        self("WebDriver:NewSession", capabilities={})

    def _read(self):
        size = b""
        while (byte := self.line.recv(1)) != b":":
            if not byte:
                raise RuntimeError("Firefox closed the connection")
            size += byte
        data = b""
        while len(data) < int(size):
            data += self.line.recv(int(size) - len(data))
        return json.loads(data)

    def __call__(self, command: str, **params):
        self.number += 1
        body = json.dumps([0, self.number, command, params]).encode()
        self.line.sendall(str(len(body)).encode() + b":" + body)
        _type, _number, error, result = self._read()
        if error:
            raise RuntimeError(f"{command}: {error.get('message')}")
        return result.get("value", result) if isinstance(result, dict) else result

    def run(self, script: str, *args, chrome: bool = False):
        self("Marionette:SetContext", value="chrome" if chrome else "content")
        try:
            return self("WebDriver:ExecuteAsyncScript", args=list(args), sandbox="system" if chrome else None, scriptTimeout=30000,
                        script="const done = arguments[arguments.length - 1], args = arguments;"
                               f"(async () => {{ {script} }})().then(done, e => done('FAILED ' + e));")
        finally:
            self("Marionette:SetContext", value="content")

    def close(self) -> None:
        try:
            self("Marionette:Quit", flags=["eForceQuit"])
            self.program.wait(10)
        except Exception:
            self.program.kill()
            self.program.wait(10)


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


class Extension:
    """The popup opened in a tab behind the form's tab, so it takes the form's tab for the one you are looking at."""

    def __init__(self, firefox: Firefox):
        self.firefox = firefox
        self.form = firefox("WebDriver:GetWindowHandle")
        self.address = firefox.run("return WebExtensionPolicy.getByID(args[0]).getURL('popup.html');", ADDON, chrome=True)

    def open(self) -> None:
        before = set(self.firefox("WebDriver:GetWindowHandles"))
        self.firefox.run("gBrowser.addTab(args[0], {triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(), inBackground: true});",
                         self.address, chrome=True)
        for _ in range(100):
            new = set(self.firefox("WebDriver:GetWindowHandles")) - before
            if new:
                break
            time.sleep(0.05)
        self.firefox("WebDriver:SwitchToWindow", handle=new.pop(), focus=False)
        self.wait("!/^Looking/.test(document.getElementById('status').textContent)")

    def wait(self, condition: str) -> None:
        for _ in range(600):
            if self.firefox.run(f"return document.readyState === 'complete' && !!document.getElementById('status') && ({condition});") is True:
                return
            time.sleep(0.05)
        raise AssertionError(f"waited too long for {condition}: {self.text()}")

    def text(self) -> str:
        return self.firefox.run("return document.body.innerText;")

    def status(self) -> str:
        return self.firefox.run("return document.getElementById('status').textContent;")

    def fill(self) -> None:
        self.firefox.run("document.getElementById('fill').click();")
        self.wait("!document.getElementById('fill').disabled && !/\u2026/.test(document.getElementById('status').textContent)")

    def close(self) -> None:
        self.firefox("WebDriver:CloseWindow")
        self.firefox("WebDriver:SwitchToWindow", handle=self.form, focus=True)


READ = """const d = document, v = i => d.getElementById(i) && d.getElementById(i).value;
return { n: v('n'), state: window.wrappedJSObject ? window.wrappedJSObject.state : window.state, e: v('e'), p: v('p'), z: v('z'), c: v('c'), l: v('l'), q: v('q'), s: v('s'),
  w: (d.querySelector('[name=w]:checked') || {}).value, b: [...d.querySelectorAll('[aria-pressed=true]')].map(b => b.textContent),
  t: d.getElementById('t').checked, sent: !!(window.wrappedJSObject || window).sent, marked: d.querySelectorAll('[data-hanapply]').length };"""
FILLED = {"n": "Jane Doe", "state": "Jane Doe", "e": "jane@example.com", "p": "+1 757-555-0123", "z": "", "c": "United States", "l": "Doe", "q": "", "s": "",
          "w": "y", "b": ["No"], "t": False, "sent": False, "marked": 3}


READ_LISTS = """const w = window.wrappedJSObject || window, v = i => (document.getElementById(i) || {}).value;
return { country: w.chosen_country, town: w.chosen_town, odd: w.chosen_odd, state: document.getElementById('state').textContent, jobs: ['c1', 't1', 's1', 'c2', 't2', 's2', 'c3'].map(v),
  wrong: !!w.wrong, optional: w.opened.includes('hidden'), marked: [...document.querySelectorAll('[data-hanapply]')].map(e => e.className), open: document.querySelectorAll('.select__menu-list').length };"""
LISTS_FILLED = {"country": "United States", "town": "Norfolk, Virginia, United States", "odd": None, "state": "Virginia",
                "jobs": ["Beta", "Cook", "01/2022", "Gamma", "Clerk", "05/2020", None], "wrong": False, "optional": False, "marked": ["control"], "open": 0}


SAVED = []
SAVE = "document.getElementById('key').value = args[0]; document.querySelector('#keyForm button').click();"


# Five parts that don't depend on each other, each in a Firefox of its own, at the same time. Only the first starts without a helper.
def first_use(firefox: Firefox, popup: Extension, pages: str, start_helper) -> None:
    firefox("WebDriver:Navigate", url=pages + "/form")
    popup.open()
    check("it asks for the key first", firefox.run("return document.getElementById('keyForm').hidden;"), False)
    firefox.run(SAVE, KEY)
    popup.wait("/isn't running/.test(document.getElementById('status').textContent)")
    check("it says so when the helper isn't running", firefox.run("return document.getElementById('fill').disabled;"), True)
    popup.close()

    asked = start_helper()
    popup.open()
    check("it is ready", popup.status(), 'Ready, with the profile "admin".')
    popup.fill()
    check("the popup says what happened", popup.status(), "Done. Nothing was submitted.")
    needs = firefox.run("return [...document.querySelectorAll('#needs span')].map(x => x.textContent);")
    check("what is left for you", needs, ["What is your favorite color?", "City", "I certify that this is true"])
    popup.close()
    check("the form is filled and not sent", firefox.run(READ), FILLED)
    check("the page's link went along", any(a["url"] == pages + "/form" for a in asked), True)

    firefox("WebDriver:Navigate", url=pages + "/inside")
    popup.open()
    popup.fill()
    popup.close()
    firefox("WebDriver:SwitchToFrame", id=0)
    check("a form inside another site's page", firefox.run(READ), FILLED)
    firefox("WebDriver:SwitchToFrame")


def dropdowns(firefox: Firefox, popup: Extension, pages: str) -> None:
    firefox("WebDriver:Navigate", url=pages + "/lists")
    popup.open()
    popup.fill()
    popup.close()
    check("dropdowns the site draws itself, and your jobs", firefox.run(READ_LISTS), LISTS_FILLED)


def documents(firefox: Firefox, popup: Extension, pages: str) -> None:
    read = """const w = window.wrappedJSObject || window, v = i => document.getElementById(i).value;
        return [w.got, v('n'), v('l'), document.querySelectorAll('[data-hanapply]').length];"""
    filled = ["the resume", "Jane Doe", "Dear team", 1]
    firefox("WebDriver:Navigate", url=pages + "/documents")
    popup.open()
    popup.fill()
    needs = firefox.run("return [...document.querySelectorAll('#needs span')].map(x => x.textContent.split(' ')[0]);")
    check("only the other file is left for you", needs, ["Transcript"])
    popup.close()
    check("the documents are attached, and the form built again is filled", firefox.run(read), filled)
    firefox("WebDriver:Navigate", url=pages + "/nothing")
    popup.open()
    firefox.run("document.getElementById('applied').click();")
    popup.wait("/^Saved/.test(document.getElementById('status').textContent)")
    check("you can say you submitted it from the next page", firefox.run("return document.getElementById('applied').hidden;"), True)
    popup.close()

    firefox("WebDriver:Navigate", url=pages + "/unknown")
    popup.open()
    popup.fill()
    check("it asks which job this is", firefox.run("return [document.getElementById('posting').hidden, document.getElementById('title').value];"), [False, "Tester"])
    firefox.run("""document.getElementById('company').value = 'Acme'; document.getElementById('description').value = 'words';
        document.querySelector('#posting button').click();""")
    popup.wait("/^Done/.test(document.getElementById('status').textContent) && document.getElementById('posting').hidden")
    popup.close()
    check("and goes on with what you say", firefox.run(read), filled)


def drafts(firefox: Firefox, popup: Extension, pages: str) -> None:
    firefox("WebDriver:Navigate", url=pages + "/long")
    popup.open()
    firefox.run("document.getElementById('fill').click();")
    popup.wait("/Drafting/.test(document.getElementById('status').textContent)")
    popup.close()   # you write one answer yourself while the drafts are made
    firefox.run("document.getElementById('own').value = 'My own words';")
    popup.open()
    popup.wait("/^Done/.test(document.getElementById('status').textContent)")
    lists = firefox.run("return ['drafts', 'needs'].map(i => [...document.querySelectorAll('#' + i + ' li > button:first-child span')].map(x => x.textContent));")
    popup.close()
    check("the drafts are listed to read, the rest is for you", lists, [["Why do you want to work here?"], ["Describe a failure.", "What is your favorite color?", "Do you like tea?"]])
    read = """return [...['why', 'own', 'no'].map(i => document.getElementById(i).value), document.querySelectorAll('[data-hanapply=draft]').length,
        document.querySelectorAll('[data-hanapply=needs]').length];"""
    check("a draft never replaces your words", firefox.run(read), ["I like it.", "My own words", "", 1, 3])
    firefox.run("document.getElementById('color').value = 'Blue'; document.getElementById('no_tea').checked = true;")
    popup.open()
    popup.wait("document.querySelectorAll('.save').length === 2")
    firefox.run("document.querySelectorAll('.save').forEach(b => b.click());")
    popup.wait("[...document.querySelectorAll('.save')].every(b => /^Saved/.test(b.textContent))")
    popup.close()
    check("your answers can be saved", sorted(SAVED), [("do you like tea", "No"), ("what is your favorite color", "Blue")])


def refusals(firefox: Firefox, popup: Extension, pages: str) -> None:
    for page, words in (("/signin", "sign-in page"), ("/nothing", "No form")):
        firefox("WebDriver:Navigate", url=pages + page)
        popup.open()
        popup.fill()
        assert words in popup.status(), popup.status()
        print(f"ok  {page}: {popup.status()}")
        popup.close()

    popup.open()
    firefox.run(SAVE, "wrong")
    popup.wait("/doesn't match/.test(document.getElementById('status').textContent)")
    print("ok  a wrong key is refused")
    popup.close()


def main() -> None:
    started, asked = [], []

    def start_helper() -> list[dict]:
        def answer(request: dict) -> dict:
            asked.append(request)
            return dict(make_plan(request["fields"], JOB, WORKED, Path("no such file"), request.get("add_job")), job=dict(JOB, status=None))
        def prepare(request: dict) -> dict:
            posting = request["posting"]
            return dict(task="1") if posting.get("typed", {}).get("company") or posting.get("blocks") else dict(missing=dict(title=posting["title"]))
        steps = iter(range(1000))
        def draft(request: dict) -> dict:
            return dict(task="none" if "failure" in request["question"] else "draft")

        def task(request: dict) -> dict:
            if request["task"] != "1":
                time.sleep(0.5)
                return dict(state="done", text="I like it.") if request["task"] == "draft" else dict(state="failed", error="nothing honest")
            return dict(state="working", step="Making them") if next(steps) % 2 == 0 else dict(state="done", files=FILES)

        routes = {"/answers": answer, "/draft": draft, "/save": lambda asked: SAVED.append((asked["save_as"], asked["value"])) or {}, "/prepare": prepare, "/applied": lambda _asked: dict(job=dict(JOB, status="applied")),
                  "/task": task}
        try:
            helper = Helper(routes, "admin", KEY)
        except OSError:
            raise RuntimeError("Stop the helper first (Ctrl-C in its window): this check listens in its place.") from None
        started.append(helper)
        threading.Thread(target=helper.serve_forever, daemon=True).start()
        return asked

    pages = ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=pages.serve_forever, daemon=True).start()
    address, up, problems = f"http://127.0.0.1:{pages.server_address[1]}", threading.Event(), []

    def run(part) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            firefox = None
            try:
                firefox = Firefox(folder)
                firefox("Addon:Install", path=str(PROJECT_DIR / "firefox_extension"), temporary=True)
                popup = Extension(firefox)
                if part is first_use:
                    return part(firefox, popup, address, lambda: (start_helper(), up.set())[0])
                if not up.wait(60):
                    raise RuntimeError("the helper never started")
                popup.open()
                firefox.run(SAVE, KEY)
                popup.wait("/^Ready/.test(document.getElementById('status').textContent)")
                popup.close()
                part(firefox, popup, address)
            except BaseException:
                problems.append(f"{part.__name__}: {traceback.format_exc()}")
            finally:
                if firefox:
                    firefox.close()

    parts = [threading.Thread(target=run, args=(part,)) for part in (first_use, dropdowns, documents, drafts, refusals)]
    for part in parts:
        part.start()
    for part in parts:
        part.join()
    for server in started + [pages]:
        server.shutdown()
    if problems:
        sys.exit("\n".join(problems))
    print("\nAll extension checks passed.")


if __name__ == "__main__":
    main()
