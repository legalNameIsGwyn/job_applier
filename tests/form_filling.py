"""Fills made-up forms in a hidden browser and checks the result. Run it:  python -m tests.form_filling

Nothing is downloaded or sent: the forms are written here, and the model is never called.
"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

import applying.sites.standard_form as standard_form
from applying.answers.education import parse_degree, parse_years, pick_degree
from applying.answers.engine import Answerer
from applying.sites.form_scan_js import SCAN_JS
from filtering.hard_blockers import blocked_reason

RESUME = {"name": "Jane Doe", "contact": {"email": "jane@example.com", "phone": "757-555-0123", "location": "Norfolk, VA", "zip": "23510"},
          "education": [{"degree": "B.S. in Computer Science", "school": "Saint Louis University", "years": "08/2020 - 07/2024"}]}

PHONE_FORM = """
<label for=a>Email</label><input id=a>
<label for=b>Mobile Number *</label><input id=b value="+1">
<label for=c>Home phone</label><input id=c value="(___) ___-____">
<label for=d>Work phone</label><input id=d value="+1 804 555 9999">
<label for=e>Phone country code</label><input id=e value="+1">
<label for=f>Phone<span>*</span> <span>Required</span></label><input id=f type=tel aria-label="Phone number with country code">
<label for=g>Fax</label><input id=g aria-label="Phone number with country code">
"""


# Like Ashby: uploading a resume makes the site build the whole form again a moment later, with empty boxes.
REDRAW_FORM = """
<input type=file id=auto><div id=form></div>
<script>
  let drawn = 0;
  const draw = () => { drawn++; document.getElementById('form').innerHTML = `
    <label for=n>Full Name *</label><input id=n>
    <label for=e>Email *</label><input id=e>
    <label for=p>Phone Number *</label><input id=p value="START">
    <fieldset><legend>Are you legally authorized to work in the U.S.? *</legend>
      <label><input type=radio name=w value=y>Yes</label><label><input type=radio name=w value=n>No</label></fieldset>
    <label for=l>Cover letter</label><textarea id=l></textarea>
    <label for=r>Resume *</label><input type=file id=r>
    <label for=z>Zip code *</label><input id=z>`; };
  draw();
  document.getElementById('auto').addEventListener('change', () => WHEN);
</script>"""


# Like Greenhouse: the list holds the first 100 schools, and typing looks up the rest a moment later.
SCHOOL_FORM = """
<label for=s>School *</label><input id=s role=combobox autocomplete=off><div id=picked></div><ul role=listbox id=list></ul>
<script>
  const all = [...Array(150).keys()].map(i => 'Academy ' + String(i).padStart(3, '0')).concat(SCHOOLS);
  const box = document.getElementById('s'), list = document.getElementById('list');
  const show = names => { list.innerHTML = ''; names.forEach(n => { const o = document.createElement('li');
    o.setAttribute('role', 'option'); o.textContent = n; o.onclick = () => { picked.textContent = n; show([]); box.value = ''; }; list.append(o); }); };
  box.onclick = () => show(all.slice(0, 100));
  box.onkeydown = e => { if (e.key === 'Escape') { show([]); box.value = ''; } };
  box.oninput = () => setTimeout(() => show(all.filter(n => n.toLowerCase().includes(box.value.toLowerCase())).slice(0, 100)), 400);
</script>"""


# Like Ashby: the * is drawn by CSS, Yes / No are two buttons, and the city lookup answers after 900 ms.
ASHBY_FORM = """
<style>._required_1::after { content: "*" }</style>
<div><label class="_heading_1 _required_1" for=x1>Are you 18 years of age or older?</label><div class=q>BUTTONS<input type=checkbox tabindex=-1 name=x1></div></div>
<div><label class="_heading_1 _required_1" for=x2>Will you now or in the future require sponsorship for employment visa status?</label><div class=q>BUTTONS<input type=checkbox tabindex=-1 name=x2></div></div>
<div><label class="_heading_1 _required_1" for=x3>Have you ever applied to Acme before?</label><div class=q>BUTTONS<input type=checkbox tabindex=-1 name=x3></div></div>
<div><label class="_heading_1 _required_1" for=x4>Location</label><div><input id=city role=combobox aria-haspopup=listbox></div></div>
<div><label class="_heading_1" for=x5>Nickname</label><div><input id=nick></div></div>
<ul role=listbox id=list></ul>
<script>
  document.querySelectorAll('.q button').forEach(b => b.onclick = () => {
    b.parentElement.querySelectorAll('button').forEach(o => o.setAttribute('aria-pressed', String(o === b))); });
  const box = document.getElementById('city'), list = document.getElementById('list');
  box.oninput = () => setTimeout(() => { list.innerHTML = ''; CITIES.forEach(n => { const o = document.createElement('li');
    o.setAttribute('role', 'option'); o.textContent = n; o.onclick = () => { box.value = n; list.innerHTML = ''; }; list.append(o); }); }, 900);
  box.onkeydown = e => { if (e.key === 'Escape') { list.innerHTML = ''; box.value = ''; } };
</script>""".replace("BUTTONS", "<button aria-pressed=false>Yes</button><button aria-pressed=false>No</button>")


# Like Appcast: no labels, names or ids. The question is a plain paragraph, and its * is drawn by CSS.
def _plain(question: str, box: str, mark: str = "star") -> str:
    return f"<li class='question ng-valid'><div><p class='{mark}'>{question}</p></div><div>{box}</div></li>"


PLAIN_TEXT_FORM = ("<style>.star::after { content: '*' }</style><form><ul>"
    + _plain("Legal First Name", "<input type=null placeholder=' '>") + _plain("Middle Name", "<input>", "")
    + _plain("Email", "<input type=email placeholder=' '>") + _plain("Phone", "<input type=tel placeholder='+1 XXX-XXX-XXXX'>")
    + _plain("Resume", "<button type=button>Upload Resume</button><span>A few easy steps.</span><input type=file>")
    + _plain("Zip code", "<p>We only use it to find jobs near you.</p><input>")
    + _plain("Place of Residence", "<select><option value=''><option>United States<option>Aruba</select>")
    + _plain("Do you have reliable transportation?", "<label><input type=radio name=9f3c value=1>Yes</label><label><input type=radio name=9f3c value=2>No</label>")
    + _plain("Nickname", "<span class=star style='display:none'>Fill it in</span><input>", "")
    + _plain("Favorite color", "<span class=required>*</span><input placeholder=Color>", "")
    + "</ul></form>")


def _boxes(name: str, title: tuple[str, str], options: list[str], own_mark: str = "") -> str:
    return (f"<fieldset><label class='{title[0]}' for={name}>{title[1]}</label>" + "".join(
        f"<div><span><input type=checkbox id={name}{i}></span><label for={name}{i}>{o}{own_mark}</label></div>"
        for i, o in enumerate(options)) + "</fieldset>")


# Like Ashby: the question's title is marked as required, and its boxes are not.
CHECKBOX_FORM = ("<style>._required_1::after { content: '*' }</style>"
    + _boxes("hear", ("_required_1", "How did you hear about Acme?"), ["Company Website", "LinkedIn", "Other Job Boards"])
    + _boxes("langs", ("_required_1", "Which of these tools have you used at work?"), ["Foo", "Bar"])
    + _boxes("opt", ("_heading_1", "How did you hear about our podcast?"), ["LinkedIn", "Other"])
    + _boxes("own", ("_required_1", "Agreements"), ["I agree to the privacy policy", "I am at least 18"], " *"))


def _list(box_id: str, label: str, options: list[str]) -> str:
    return (f"<label for={box_id}>{label} *</label><select id={box_id}><option value=''>Select"
            + "".join(f"<option>{o}" for o in options) + "</select>")


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
EDUCATION_FORM = (
    _list("sch", "School", ["Other", "Saint Louis University"])
    + _list("deg", "Degree", ["High School", "Associate's Degree", "Bachelor's Degree", "Master's Degree"])
    + _list("maj", "Discipline", ["Computer Engineering", "Computer Science", "Other"])
    + _list("sm", "Start date month", MONTHS) + "<label for=sy>Start date year *</label><input id=sy>"
    + _list("em", "End date month", MONTHS) + "<label for=ey>End date year *</label><input id=ey>"
    + "<label for=emp>Company name *</label><input id=emp>"
    + "<label for=jy>Start date year *</label><input id=jy>" + _list("jm", "End date month", MONTHS)
    + "<label for=gd>Expected graduation date *</label><input id=gd>")


def _fill(page, html: str, resume_file: Path | None = None, letter_file: Path | None = None, learned: str = "{}"):
    page.goto("about:blank")   # a fresh page, so the scripts of the last one are gone
    page.set_content(html)
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "learned.json").write_text(learned, encoding="utf-8")
        answerer = Answerer(RESUME, {"title": "Tester", "company": "Acme"}, ask=lambda _prompt: "",
                            learned_file=Path(folder) / "learned.json", ask_unknown=False, draft_free_text=False)
        return standard_form.fill_form(page, answerer, resume_file, letter_file)


def _check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def test_phone(page) -> None:
    report = _fill(page, PHONE_FORM)
    _check("a box holding only +1 gets the number", page.input_value("#b"), "+1 757-555-0123")
    _check("an empty mask gets the number", page.input_value("#c"), "757-555-0123")
    _check("a number that is already there is kept", page.input_value("#d"), "+1 804 555 9999")
    _check("a country code box is left alone", page.input_value("#e"), "+1")
    _check("a * only on the visible label counts, and the code is added when asked for", page.input_value("#f"), "+1 757-555-0123")
    _check("without a * it stays optional", page.input_value("#g"), "")
    _check("nothing is left for you", report.attention, [])


def _documents(folder: str) -> tuple[Path, Path]:
    from docx import Document
    resume, letter = Path(folder) / "resume.docx", Path(folder) / "letter.docx"
    Document().save(str(resume))
    doc = Document()
    doc.add_paragraph("Dear team")
    doc.save(str(letter))
    return resume, letter


def _check_redraw(page, name: str, when: str, start: str = "") -> None:
    with tempfile.TemporaryDirectory() as folder:
        report = _fill(page, REDRAW_FORM.replace("WHEN", when).replace("START", start), *_documents(folder))
    page.wait_for_timeout(500)
    got = {i: page.input_value("#" + i) for i in "nepzl"}
    phone = "+1 757-555-0123" if start else "757-555-0123"
    _check(f"{name}: every box is filled", got, {"n": "Jane Doe", "e": "jane@example.com", "p": phone, "z": "23510", "l": "Dear team"})
    _check(f"{name}: the choice is made", page.locator("input[value=y]").is_checked(), True)
    _check(f"{name}: the resume is attached", page.evaluate("document.getElementById('r').files.length"), 1)
    _check(f"{name}: nothing is left for you", report.attention, [])
    labels = [label for label, _value, _source in report.filled]
    _check(f"{name}: each answer is reported once", len(labels), len(set(labels)))


def test_redraw(page) -> None:
    _check_redraw(page, "no redraw", "0")
    _check_redraw(page, "redraw at once", "draw()")
    _check_redraw(page, "redraw while filling", "setTimeout(draw, 60)")
    _check_redraw(page, "redraw after the last box", "setTimeout(draw, 700)")
    _check_redraw(page, "two redraws, phone starts at +1", "{setTimeout(draw, 60); setTimeout(draw, 1500)}", "+1")
    _check_redraw(page, "boxes emptied, not rebuilt", "setTimeout(() => ['n', 'e', 'p'].forEach(i => document.getElementById(i).value = ''), 600)")


def test_school(page) -> None:
    cases = [
        ("the school is searched for", "['East Saint Louis University', 'Saint Louis University - Madrid', 'Saint Louis University', 'Other']", "Saint Louis University"),
        ("St. counts as Saint", "['St. Louis University', 'St. Louis College', 'Other']", "St. Louis University"),
        ("a school that isn't listed becomes Other", "['Another College', 'Other', 'St. Louis College']", "Other"),
        ("two campuses and no plain name: Other", "['Saint Louis University - Madrid', 'Saint Louis University - Main', 'Other']", "Other"),
    ]
    for label, schools, wanted in cases:
        report = _fill(page, SCHOOL_FORM.replace("SCHOOLS", schools))
        _check(label, page.inner_text("#picked"), wanted)
        _check("   nothing is left for you", report.attention, [])
    report = _fill(page, SCHOOL_FORM.replace("SCHOOLS", "['Another College']"))
    _check("no school and no Other: left for you", (page.inner_text("#picked"), len(report.attention)), ("", 1))
    page_form = "<label for=s>School *</label><select id=s><option value=''>Select<option>Other<option>Saint Louis University</select>"
    _fill(page, page_form)
    _check("an ordinary list works too", page.input_value("#s"), "Saint Louis University")


def test_education(page) -> None:
    report = _fill(page, EDUCATION_FORM, learned='{"end date month": "May", "start date year": "1999"}')
    got = {i: page.input_value("#" + i) for i in ("sch", "deg", "maj", "sm", "sy", "em", "ey", "gd")}
    _check("education is filled from the resume", got, {"sch": "Saint Louis University", "deg": "Bachelor's Degree", "maj": "Computer Science",
           "sm": "August", "sy": "2020", "em": "July", "ey": "2024", "gd": "07/2024"})
    _check("a job's dates are not guessed", (page.input_value("#jy"), page.input_value("#jm")), ("", ""))
    _check("they are listed for you", [label for label, _why in report.attention], ["Company name", "Start date year", "End date month"])


def test_degrees(_page) -> None:
    ours = "Bachelor of Science in Computer Science - Cum Laude"
    _check("degree and major are split", parse_degree(ours), ("Bachelor of Science", "Computer Science"))
    cases = [(["Bachelor of Arts", "Bachelor of Science"], "Bachelor of Science"), (["BA", "BS", "MS"], "BS"),
             (["Some college, no bachelor's degree", "Bachelor's degree"], "Bachelor's degree"),
             (["Bachelor of Science in Nursing", "Bachelors"], "Bachelors"),
             (["Bachelor of Arts", "Master of Science"], None), (["Associate's", "Master's"], None)]
    for options, wanted in cases:
        _check(f"degree from {options}", pick_degree(ours, options), wanted)
    _check("B.S. is a Bachelor's", pick_degree("B.S. in Biology", ["Bachelor of Arts", "Bachelor's Degree"]), "Bachelor's Degree")
    for text, wanted in [("08/2020 - 07/2024", ((8, "2020"), (7, "2024"))), ("Aug 2020 - May 2024", ((8, "2020"), (5, "2024"))),
                         ("2020-2024", ((None, "2020"), (None, "2024"))), ("2024", ((None, ""), (None, "2024"))),
                         ("08/2020 - Present", ((8, "2020"), (None, "")))]:
        _check(f"dates from {text}", parse_years(text), wanted)


def test_clearance(_page) -> None:
    for text, blocked in [("U.S. clearance eligibility may be required depending on program.", True),
                          ("Must be a U.S. Person due to export-controlled information.", False),
                          ("No clearance required.", False)]:
        _check(f"blocked={blocked}: {text}", bool(blocked_reason("Engineer", text)), blocked)


def test_ashby(page) -> None:
    report = _fill(page, ASHBY_FORM.replace("CITIES", "['Norfolk, England, United Kingdom', 'Norfolk, Nebraska, United States', 'Norfolk, Virginia, United States']"))
    chosen = [page.locator(".q").nth(i).locator("button[aria-pressed=true]").all_inner_texts() for i in range(3)]
    _check("18 or older: Yes, sponsorship: No, unknown question: not guessed", chosen, [["Yes"], ["No"], []])
    _check("the unanswered one is listed for you", [label for label, _why in report.attention], ["Have you ever applied to Acme before?"])
    _check("the city in the right state is picked", page.input_value("#city"), "Norfolk, Virginia, United States")
    _check("an optional box stays blank", page.input_value("#nick"), "")
    report = _fill(page, ASHBY_FORM.replace("CITIES", "['Norfolk, Nebraska, United States']"))
    _check("a city in another state is never picked", (page.input_value("#city"), "Location" in dict(report.attention)), ("", True))


def test_checkbox_groups(page) -> None:
    report = _fill(page, CHECKBOX_FORM)
    ticked = page.evaluate("[...document.querySelectorAll('input:checked')].map(b => b.id)")
    _check("a required group gets the one box that fits", ticked, ["hear1"])
    _check("an unknown group and boxes required on their own are left for you", [label for label, _why in report.attention],
           ["Which of these tools have you used at work?", "I agree to the privacy policy", "I am at least 18"])


def test_plain_text_questions(page) -> None:
    page.goto("about:blank")
    page.set_content(PLAIN_TEXT_FORM)
    found = [(f["label"].strip(), f["required"]) for f in page.evaluate(SCAN_JS)]
    _check("questions in plain text, marked by styling, are read and required; the others stay optional", found,
           [("Legal First Name", True), ("", False), ("Email", True), ("Phone", True), ("Resume", True), ("Zip code", True),
            ("Place of Residence", True), ("", False), ("Color", False), ("Do you have reliable transportation?", True)])
    with tempfile.TemporaryDirectory() as folder:
        report = _fill(page, PLAIN_TEXT_FORM, *_documents(folder))
    values = page.evaluate("[...document.querySelectorAll('input:not([type=radio]):not([type=file])')].map(b => b.value)")
    _check("they get your details, and optional ones stay blank", values, ["Jane", "", "jane@example.com", "757-555-0123", "23510", "", ""])
    _check("the resume is attached", page.evaluate("document.querySelector('input[type=file]').files.length"), 1)
    _check("what it can't answer is left for you", {label for label, _why in report.attention}, {"Place of Residence", "Do you have reliable transportation?"})


def test_apply_button(page) -> None:
    """Getting from a job description to its form: other kinds of Apply buttons, a new tab, and boxes without a type."""
    from applying.sites.find_form import open_generic_form, open_standard_form
    site = "https://apply.example.test/"
    form = "<form><label for=a>Name</label><input id=a><label for=b>Email</label><input id=b><label for=c>Phone</label><input id=c></form>"
    go = "location.href='/form'"
    pages = {"tag": f"<my-button onclick=\"{go}\" style='display:block'>Apply now</my-button><button>Apply filters</button>",
             "input": f"<input type=submit value='Apply Now' onclick=\"{go}\">", "tab": "<a href='/form' target=_blank>Apply Now</a>",
             "div": f"<div onclick=\"{go}\">Apply for this position</div>", "old": f"<button onclick=\"{go}\">Apply on company site</button>", "none": "<p>Nothing here</p>"}
    page.context.route(site + "**", lambda route: route.fulfill(body=pages.get(route.request.url.rsplit("/", 1)[1], form), content_type="text/html"))
    _check("a form whose boxes have no type is found", open_generic_form(page, site + "form") is not None, True)
    for name in pages:
        for opener in (open_generic_form, open_standard_form):
            found = opener(page, site + name)
            _check(f"Apply button ({name}, {opener.__name__})", (found is not None, len(page.context.pages)), (name != "none", 1))


def test_never_settles(page) -> None:
    with tempfile.TemporaryDirectory() as folder:
        report = _fill(page, REDRAW_FORM.replace("WHEN", "setInterval(draw, 15)").replace("START", ""), *_documents(folder))
    _check("a form that never stops changing is left for you", bool(report.attention), True)


def main() -> None:
    standard_form.review_page = lambda *args: None   # no model in these checks
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        for test in (test_phone, test_ashby, test_checkbox_groups, test_plain_text_questions, test_school, test_education, test_degrees, test_clearance, test_redraw, test_apply_button, test_never_settles):
            test(page)
        browser.close()
    print("\nAll form checks passed.")


if __name__ == "__main__":
    main()
