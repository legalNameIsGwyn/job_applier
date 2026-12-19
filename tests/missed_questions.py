"""Checks the questions the form filler used to miss: required in words, repeated, reasons for leaving, county, address boxes,
First and Last under the title Name,
choices that don't take a click, and review remarks that must not stop a form. A made-up page and person; nothing is sent.
Run it:  python -m tests.missed_questions
"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

import applying.sites.standard_form as standard_form
from applying.answers.about_job import why_left
from applying.answers.engine import Answerer
from applying.answers.review import apply_verdicts
from applying.report import open_questions
from applying.sites.redrawn_form import scan
from runtime.run_mode import set_parking

RESUME = {
    "name": "Ana Reyes", "contact": {"email": "ana@example.com", "phone": "555-010-0000", "location": "Phoenix, AZ", "county": "Maricopa",
                                     "address": "100 Main Street", "zip": "85001"},
    "experience": [{"company": "Corner Shop", "role": "Clerk", "years": "2025 - Present"},
                   {"company": "Northwind Corp.", "role": "Clerk", "years": "2023 - 2024", "reason_for_leaving": "The store closed."},
                   {"company": "Initech", "role": "Clerk", "years": "2021 - 2022", "reason_for_leaving": "My contract ended."}],
}
JOBS = "".join(f"<section><h3>Job</h3><label for=c{n}>Company name</label><input type=text id=c{n} value='{c}'>"
               f"<label for=l{n}>Reason For Leaving? *</label><input type=text id=l{n}></section>"
               for n, c in enumerate(["Northwind Corp", "Initech", "Corner Shop"]))
PAGE = f"""<form>
<div><label>First Name<span><em> (required)</em></span></label><input type=text id=first></div>
<div><label for=n>Nickname</label><input type=text id=n></div>
<label for=v>Cover note Not Required</label><input type=text id=v>
<label for=county>County *</label><input type=text id=county>
<div><p>How many chairs have you repaired?</p><div><label for=q>Question Required</label><input type=text id=q name=multiQuestionAnswer1995340></div></div>
<fieldset><legend>Are you eligible for employment in the United States? <span>Required</span></legend>
  <div style="position:relative"><input type=radio name=e id=e1 value=1 onclick="if (event.isTrusted) event.preventDefault()"><label>Yes</label></div>
  <div><input type=radio name=e id=e2 value=2><label for=e2>No</label></div></fieldset>
<label for=a>Address Line 1 *</label><input type=text id=a role=combobox aria-autocomplete=list oninput="s.hidden=false" onblur="s.hidden=true">
<ul id=s role=listbox hidden><li role=option>100 Main Street, Reno, NV</li></ul>
<label for=st>State *</label><div style="position:relative" onclick="st.focus()"><input type=text id=st aria-autocomplete=list onfocus="draw()" oninput="draw()" onkeydown="if (event.key == 'Enter') m.firstChild.click()">
<span id=shown style="position:absolute;inset:0" class=x-single-value>Select a state</span></div><div class=x-menu-list id=m style="position:fixed;top:-900px"></div>
<script>function draw() {{ const all = ['AK', 'AL', 'AR', 'AZ'], t = st.value.toUpperCase();
  m.innerHTML = (t ? all.filter(x => x.includes(t)) : all.slice(0, 2)).map(x => `<div role=listitem onclick="st.value=''; shown.textContent='${{x}}'; m.innerHTML=''">${{x}}</div>`).join(''); }}</script>
{JOBS}</form>"""


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def reasons() -> None:
    check("the job named in the question", why_left("Reason for leaving Initech", {}, RESUME), "My contract ended.")
    check("the last job you left", why_left("Reason for leaving your last employer", {}, RESUME), "The store closed.")
    check("not clear which job: you are asked", why_left("Reason for leaving", {}, RESUME), None)
    check("a job you still have: you are asked", why_left("Reason for leaving", {"beside": "Corner Shop | Clerk"}, RESUME), None)
    check("current or last job: you are asked", why_left("Reason for leaving current or last job", {}, RESUME), None)


def names(page) -> None:
    pair = lambda title, n, more="": (f"<fieldset>{title}<span><label for=f{n}>First</label><input type=text id=f{n} aria-required=true {more}></span>"
                                      f"<span><label for=l{n}>Last</label><input type=text id=l{n} aria-required=true></span></fieldset>")
    legend = lambda text: f"<legend>{text}<span>*</span></legend>"

    def labels(html: str) -> list[str]:
        page.set_content(html)
        return [f["label"] for f in scan(page)]
    yours = ["First Name", "Last Name"]
    check("First and Last under the title Name", labels(pair(legend("Name"), 1)), yours)
    check("under Your Full Name", labels(pair(legend("Your Full Name"), 1)), yours)
    check("with a label as the title", labels(pair("<label>Name</label>", 1).replace("fieldset", "div class=gfield")), yours)
    check("no title, but the box says it is for your own name", labels("<label for=a>First</label><input type=text id=a autocomplete=given-name>"), ["First Name"])
    check("someone else's name stays a question", labels(pair(legend("Name of reference"), 1) + pair(legend("Emergency Contact Name"), 2)), ["First", "Last"] * 2)
    check("a second Name on the page too", labels(pair(legend("Name"), 1) + pair(legend("Name"), 2)), yours + ["First", "Last"])
    check("First with no title", labels("<label for=a>First</label><input type=text id=a>"), ["First"])
    page.set_content(pair(legend("Name"), 1) + pair(legend("Name of reference"), 2))
    answerer = Answerer(RESUME, {"title": "Tester", "company": "Acme"}, learned_file=Path("none.json"), ask_unknown=True, answer_optional=False, drafter=lambda q: "")
    report = standard_form.fill_form(page, answerer, None, None)
    check("yours is filled, the reference isn't", [page.input_value(i) for i in ("#f1", "#l1", "#f2", "#l2")], ["Ana", "Reyes", "", ""])
    check("and you are asked for the reference", [q["label"] for q in open_questions([report])], ["First", "Last"])


def form(page, learned: Path) -> None:
    def fill(given=None):
        page.set_content(PAGE)
        drafted = lambda q: "made up"
        answerer = Answerer(RESUME, {"title": "Tester", "company": "Acme", "given": given or {}}, learned_file=learned, ask_unknown=True,
                            answer_optional=False, drafter=drafted)
        return standard_form.fill_form(page, answerer, None, None)

    report = fill()
    value = page.input_value
    check("(required) in words is filled", value("#first"), "Ana")
    check("optional fields stay blank", (value("#n"), value("#v")), ("", ""))
    check("county", value("#county"), "Maricopa")
    check("eligible for employment, on a choice that ignores clicks", page.is_checked("#e1"), True)
    check("your own address, not the same street in another city", value("#a"), "100 Main Street")
    check("a state list with text over its box, that shows only its first rows, out of sight", page.inner_text("#shown"), "AZ")
    check("each job's own reason for leaving", (value("#l0"), value("#l1"), value("#l2")), ("The store closed.", "My contract ended.", ""))
    asked = open_questions([report])
    check("what is left is asked, with its real question", [(q["label"], q.get("nth")) for q in asked],
          [("How many chairs have you repaired? Question", None), ("Reason For Leaving?", 3)])
    check("and you can see which job it is about", "Corner Shop" in asked[1]["beside"], True)
    report = fill({"reason for leaving #3": "I still work there", "how many chairs have you repaired question required": "4"})
    check("your answers go in the right place", (value("#l0"), value("#l2"), value("#q")), ("The store closed.", "I still work there", "4"))
    check("nothing is left", report.attention, [])
    page.evaluate("() => { const f = document.querySelector('form'); f.innerHTML = f.innerHTML; }")
    check("the numbers are there again after the site redraws its form", [f["nth"] for f in scan(page) if f["label"] == "Reason For Leaving?"], [1, 2, 3])
    apply_verdicts(page, report, [{"item": report.entries[0], "problem": "looks odd", "suggestion": None}], "flag", None)
    check("a review remark stops nothing", (report.attention, len(report.doubts), open_questions([report])), ([], 1, []))


def main() -> None:
    reasons()
    standard_form.review_page = lambda *a: None
    set_parking(True)
    with tempfile.TemporaryDirectory() as name, sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        names(browser.new_page())
        form(browser.new_page(), Path(name) / "learned.json")
        browser.close()
    print("\nAll missed question checks passed.")


if __name__ == "__main__":
    main()
