"""Checks the r answer (keep filling from this page) on a made-up application. Run it:  python -m tests.carry_on

Nothing is sent: the pages are written here, and the model is never called.
"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from applying import question_pictures
import applying.one_job as one_job
import applying.sites.standard_form as standard_form
from applying.answers.engine import Answerer
from runtime.run_mode import parking_enabled, set_parking
from tests.form_filling import RESUME, _documents

JOB = {"job_url": "https://jobs.example.test/1", "title": "Tester", "company": "Acme"}

# Three pages. The first one goes on with a button the program doesn't know; the dropdown keeps its choice beside its box.
SITE = """
<div id=app></div><script>
  var step = 1, uploads = 0, sent = 0, picks = 0;
  const pages = {
    1: `<label for=f>First name *</label><input type=text id=f><label for=l>Last name *</label><input type=text id=l>
        <label for=e>Email *</label><input type=email id=e>
        <div><label for=d>Clearance *</label><div><div class="select__single-value" id=dv>I fixed this</div><input id=d role=combobox></div></div>
        <div><label for=r>Resume *</label><input type=file id=r><span id=rn></span></div>
        <button onclick="go(2)">FIRSTBUTTON</button><button onclick="sent++">Submit application</button><button>Help</button>`,
    2: `<label for=z>Zip code *</label><input type=text id=z><label for=p>Phone *</label><input type=tel id=p>
        <label for=m>Email *</label><input type=email id=m><button onclick="go(3)">Next</button>`,
    3: `<label for=x>First name *</label><input type=text id=x><label for=y>Last name *</label><input type=text id=y>
        <label for=w>Email *</label><input type=email id=w><button onclick="sent++">Submit application</button>` };
  const go = n => { if (step === 2) window.zip = z.value; step = n; app.innerHTML = pages[n];
    if (n === 1) { d.onclick = () => picks++; r.onchange = () => { uploads++; rn.textContent = r.files[0].name; r.value = ''; }; } };
  go(1);
</script>"""


# Workday: opening it again would lose the page you are on, so the test fails if the program does.
WORKDAY = """
<h2 id=t>My Information</h2><div id=app><label for=f>First name *</label><input type=text id=f></div>
<button id=b data-automation-id="pageFooterNextButton" onclick="next()">Save and Continue</button><script>
  var step = 1;
  const next = () => { step++; t.textContent = 'Review'; app.innerHTML = ''; b.textContent = 'Submit'; };
</script>"""


def _check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


class _Context:
    """Gives apply_to_job a page that outlives it, so the result can be looked at."""

    def __init__(self, page):
        self.page = page
        page.close = lambda: None

    def new_page(self):
        return self.page


def main() -> None:
    standard_form.review_page = lambda *args: None
    one_job.load_resume = lambda: RESUME
    one_job.save_fill_report = lambda *args: None
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        question_pictures.FOLDER = Path(folder) / "pictures"
        files = _documents(folder)
        one_job.document_files = lambda job: files
        browser = p.chromium.launch(headless=True)

        def run(replies: list[str], button: str = "Save my details", ats: str = "adp", before_again=None, submit: bool = False, site: str = SITE):
            page, asked, waiting = browser.new_page(), [], list(replies)
            page.route("**/*", lambda route: route.fulfill(body=site.replace("FIRSTBUTTON", button), content_type="text/html"))

            def ask(prompt: str = "") -> str:
                asked.append(prompt)
                reply = waiting.pop(0)
                if reply == "r" and before_again:
                    before_again(page)
                return reply
            answerer = Answerer(RESUME, JOB, ask=ask, learned_file=Path(folder) / "learned.json", ask_unknown=False, draft_free_text=False)
            result = one_job.apply_to_job(_Context(page), JOB, JOB["job_url"], ats, ask=ask, answerer=answerer, submit=submit,
                                          show_report=lambda report: None)
            _check("   every question was expected", waiting, [])
            return page, asked, result

        for parking in (False, True):
            set_parking(parking)
            page, asked, result = run(["r", "1", "a"], before_again=lambda page: page.fill("#f", "Janet"))
            _check(f"parking {parking}: r goes on to the last page", (page.evaluate("step"), page.evaluate("zip")), (3, "23510"))
            _check("   the last question is asked again, and a is recorded", (result, "Which" in asked[1], asked[0] == asked[2]), ("applied", False, True))
            _check("   the resume is attached once", page.evaluate("uploads"), 1)
            _check("   a dropdown that has an answer isn't opened", page.evaluate("picks"), 0)
            _check("   Submit is never pressed", page.evaluate("sent"), 0)
            _check("   parking is as it was", parking_enabled(), parking)
        set_parking(False)

        page, asked, result = run(["r", "q", ""], before_again=lambda page: page.fill("#f", "Janet"))
        _check("what you fixed by hand is kept", (page.input_value("#f"), page.evaluate("step"), result), ("Janet", 1, "opened"))
        page, _asked, result = run(["r", "s"], before_again=lambda page: page.evaluate("go(2)"))
        _check("from a page you moved to yourself", (page.evaluate("step"), result), (3, "skipped"))
        page, asked, result = run(["r", "a"], button="Next", ats="greenhouse")
        _check("a Greenhouse form with more pages", (page.evaluate("step"), result), (3, "applied"))
        page, asked, result = run(["r", "n"], button="Next", ats="greenhouse", submit=True)
        _check("with --submit, n leaves it open", (page.evaluate("step"), page.evaluate("sent"), result), (3, 0, "opened"))
        page, asked, result = run(["r", "q", ""], before_again=lambda page: page.evaluate("app.innerHTML = 'Thank you'"))
        _check("no form on the page: you are asked, and nothing breaks", ("can't find a form" in asked[1], result), (True, "opened"))

        def to_workday_page(page):
            page.evaluate("window.kept = true")
            page.evaluate("step = 1; t.textContent = 'My Information'; b.textContent = 'Save and Continue'")
        page, asked, result = run(["r", "a"], ats="workday", before_again=to_workday_page, site=WORKDAY)
        _check("Workday goes on from the page showing, without opening it again",
               (page.evaluate("step"), page.evaluate("window.kept"), result), (2, True, "applied"))
        browser.close()
    print("\nAll carry-on checks passed.")


if __name__ == "__main__":
    main()
