"""Fills made-up forms in a hidden browser and checks the result. Run it:  python -m tests.form_filling

Nothing is downloaded or sent: the forms are written here, and the model is never called.
"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

import applying.sites.standard_form as standard_form
from applying.answers.engine import Answerer

RESUME = {"name": "Jane Doe", "contact": {"email": "jane@example.com", "phone": "757-555-0123", "location": "Norfolk, VA", "zip": "23510"},
          "education": [{"degree": "B.S. in Computer Science", "school": "Saint Louis University"}]}

PHONE_FORM = """
<label for=a>Email</label><input id=a>
<label for=b>Mobile Number *</label><input id=b value="+1">
<label for=c>Home phone</label><input id=c value="(___) ___-____">
<label for=d>Work phone</label><input id=d value="+1 804 555 9999">
<label for=e>Phone country code</label><input id=e value="+1">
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
<div><label class="_heading_1 _required_1" for=x3>Have you previously been employed by Acme?</label><div class=q>BUTTONS<input type=checkbox tabindex=-1 name=x3></div></div>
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


def _fill(page, html: str, resume_file: Path | None = None, letter_file: Path | None = None):
    page.goto("about:blank")   # a fresh page, so the scripts of the last one are gone
    page.set_content(html)
    with tempfile.TemporaryDirectory() as folder:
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


def test_ashby(page) -> None:
    report = _fill(page, ASHBY_FORM.replace("CITIES", "['Norfolk, England, United Kingdom', 'Norfolk, Nebraska, United States', 'Norfolk, Virginia, United States']"))
    chosen = [page.locator(".q").nth(i).locator("button[aria-pressed=true]").all_inner_texts() for i in range(3)]
    _check("18 or older: Yes, sponsorship: No, unknown question: not guessed", chosen, [["Yes"], ["No"], []])
    _check("the unanswered one is listed for you", [label for label, _why in report.attention], ["Have you previously been employed by Acme?"])
    _check("the city in the right state is picked", page.input_value("#city"), "Norfolk, Virginia, United States")
    _check("an optional box stays blank", page.input_value("#nick"), "")
    report = _fill(page, ASHBY_FORM.replace("CITIES", "['Norfolk, Nebraska, United States']"))
    _check("a city in another state is never picked", (page.input_value("#city"), "Location" in dict(report.attention)), ("", True))


def test_never_settles(page) -> None:
    with tempfile.TemporaryDirectory() as folder:
        report = _fill(page, REDRAW_FORM.replace("WHEN", "setInterval(draw, 15)").replace("START", ""), *_documents(folder))
    _check("a form that never stops changing is left for you", bool(report.attention), True)


def main() -> None:
    standard_form.review_page = lambda *args: None   # no model in these checks
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        for test in (test_phone, test_ashby, test_school, test_redraw, test_never_settles):
            test(page)
        browser.close()
    print("\nAll form checks passed.")


if __name__ == "__main__":
    main()
