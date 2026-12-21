"""Checks the work history blocks, zip code, social security number, legal first name and dropdowns nobody chose yet, on a made-up form
like Taleo's. Run: python -m tests.work_history"""

import json
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from applying.answers.engine import Answerer
from applying.answers.ssn import as_asked, hidden
from applying.answers.work_history import blocks_missing, share_out
from applying.sites import standard_form
from applying.sites.redrawn_form import scan
from scoring.resume_loader import resume_values

RESUME = {"name": "Ana Cruz", "legal_name": "Ana Maria D Cruz", "contact": {"email": "a@x.test", "phone": "757-555-0123", "location": "Norfolk, VA", "address": "12345 Main Street", "zip": "23510"},
          "experience": [
              {"role": "Clerk", "company": "Corner Shop", "location": "Norfolk, VA", "years": "11/2025 - Present", "bullets": ["Served people.", "Counted stock."]},
              {"role": "Developer", "company": "Acme Corp.", "location": "Manila, PH", "years": "03/2025 - 07/2025", "bullets": ["Built things."], "reason_for_leaving": "I moved."},
              {"role": "Junior Developer", "company": "Globex", "years": "03/2024 - 03/2025", "bullets": ["Fixed things."], "reason_for_leaving": "I found a better fit."}]}

PERSONAL = """<label for=s>Source Type *</label><select id=s><option value=0>Select One...</option><option value=1>LinkedIn</option></select>
<label for=l>Legal First Name *</label><input id=l><label for=z>Zip/Postal Code * . Required. For U.S. Addresses, use only a five digit zip code.</label><input id=z>
<label for=a>Street address *</label><input id=a><label for=n>Social Security Number * . Required.</label><input id=n>"""

WORK = """<div id=all></div><script>
const M = ['January','February','March','April','May','June','July','August','September','October','November','December'];
const date = (i, w) => `<select id=${w}m${i} aria-label=Month><option value=x>Month</option>${M.map(m => `<option>${m.slice(0,3)}</option>`).join('')}</select>
  <select id=${w}y${i} aria-label=Year><option value=x>Year</option>${[2026,2025,2024,2023].map(y => `<option>${y}</option>`).join('')}</select>`;
const block = i => `<h4>Work Experience ${i+1}</h4><label for=e${i}>Enter Employer *</label><input id=e${i}><a href="#">Select</a>
  <label for=t${i}>Job Title *</label><input id=t${i}><p>Start Date</p>${date(i,'s')}<p>End Date</p>${date(i,'f')}
  <label for=p${i}>Phone</label><input id=p${i}><label for=r${i}>Reason For Leaving *</label><textarea id=r${i}></textarea>
  <label for=d${i}>Responsibilities and Achievements *</label><textarea id=d${i} maxlength=20></textarea><a href="#">Remove Work Experience</a>`;
let n = START; const draw = () => { document.getElementById('all').innerHTML = NOTE + [...Array(n).keys()].map(block).join('') +
  '<a href="#" onclick="setTimeout(() => {n++; draw()}, 500); return false">Add Work Experience</a>'; };
draw();</script>"""


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def fill(page, html: str, resume: dict = RESUME, given: dict | None = None):
    page.goto("about:blank")
    page.set_content(html)
    with tempfile.TemporaryDirectory() as folder:
        learned = Path(folder) / "learned.json"
        learned.write_text(json.dumps({"social security number required": "123456789", "job title": "Wrong", "phone": "Wrong"}), encoding="utf-8")
        answerer = Answerer(resume, {"title": "Tester", "company": "Initech", "given": given or {}}, ask=lambda _p: "", learned_file=learned, ask_unknown=False, draft_free_text=True, drafter=lambda q: "made up")
        return standard_form.fill_form(page, answerer, None, None)


def shown(page, i: int) -> list[str]:
    chosen = "e => e.options[e.selectedIndex].text"
    return [page.input_value(f"#{k}{i}") for k in "et"] + [page.eval_on_selector(f"#{k}{i}", chosen) for k in ("sm", "sy", "fm", "fy")] + [page.input_value(f"#{k}{i}") for k in "rdp"]


def main() -> None:
    standard_form.review_page = lambda *args: None
    check("legal first name leaves out the last name and an initial", resume_values(RESUME)["legal_first"], "Ana Maria")
    for label, longest, wanted in [("Social Security Number", None, "123-45-6789"), ("SSN (no dashes)", None, "123456789"), ("SSN", 9, "123456789"), ("Order number", None, "123456789")]:
        check(f"{label}, room for {longest}", as_asked("123456789", label, longest), wanted)
    check("nine digits only", (as_asked("1234", "SSN", None), as_asked("123-45-6789", "Last 4 of your SSN", None)), ("1234", "123-45-6789"))
    check("what is shown instead", hidden("123-45-6789"), "(hidden, 9 digits)")
    jobs = RESUME["experience"]
    check("a block that names an employer keeps it, the empty ones get the rest in order", [j["company"] for j in share_out(jobs, ["", "ACME", ""])], ["Corner Shop", "Acme Corp.", "Globex"])
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        report = fill(page, PERSONAL)
        check("the personal page", [page.input_value(f"#{k}") for k in "slzan"], ["1", "Ana Maria", "23510", "12345 Main Street", "123-45-6789"])
        check("the number is hidden in the report", [v for lb, v, _s in report.filled if "Social" in lb] + [str(report.filled).count("6789")], ["(hidden, 9 digits)", 0])
        for start, note in (("1", "''"), ("0", "'<p>You must enter at least 1 entries in the section.</p>'")):
            report = fill(page, WORK.replace("START", start).replace("NOTE", note))
            check(f"starting with {start}: the job you have now, without an end date", shown(page, 0), ["Corner Shop", "Clerk", "Nov", "2025", "Month", "Year", "", "Served people.", ""])
            check("the job before it", shown(page, 1), ["Acme Corp.", "Developer", "Mar", "2025", "Jul", "2025", "I moved.", "Built things.", ""])
            check("the first job", shown(page, 2), ["Globex", "Junior Developer", "Mar", "2024", "Mar", "2025", "I found a better fit.", "Fixed things.", ""])
            check("no more than your jobs, and only the unknown reason is left", (page.locator("h4").count(), [lb for lb, _w in report.attention]), (3, ["Reason For Leaving"]))
        fill(page, WORK.replace("START", "0").replace("NOTE", "''"))
        check("not asked for: nothing is added", page.locator("h4").count(), 0)
        page.goto("about:blank")
        page.set_content(WORK.replace("START", "2").replace("NOTE", "''"))
        page.fill("#e0", "Somewhere else")
        check("a job that isn't on your resume is there: nothing is added", blocks_missing(RESUME, scan(page)), 0)
        page.set_content("<label for=c>Current company *</label><input id=c><label for=t>Current title *</label><input id=t><label for=p>Phone *</label><input id=p>")
        check("two questions about your last job are no work history", [f.get("section") for f in scan(page)], [None, None, None])
        browser.close()
    print("\nAll work history checks passed.")


if __name__ == "__main__":
    main()
