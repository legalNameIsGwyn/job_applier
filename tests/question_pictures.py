"""Checks the pictures of what a form needs from you (applying/question_pictures.py). Run it:  python -m tests.question_pictures

Nothing is sent: the page is written here. --keep FOLDER saves the pictures there, to look at them.
"""

import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
from playwright.sync_api import sync_playwright

from applying import question_pictures as pictures
from applying.answers.matching import question_key
from applying.report import Report
from runtime.run_mode import set_parking

PHOTO = "Photo f"   # how the scan names a file box: its label and its id
URL = "https://jobs.example.test/1"
FORM = """<style>body{font:16px sans-serif;margin:30px} p{margin:30px 0} label{display:block}</style><h1>Join Acme</h1>
<p><label for=n>Name *</label><input id=n value="Ana Reyes"></p><div style="height:900px">A long text about the job.</div>
<h2>About your experience</h2><p>Count paid work only.</p>
<p><label for=y>Years of experience *</label><input id=y></p>
<fieldset><legend>Select one to submit. *</legend><label><input type=radio name=r style="opacity:0;position:absolute;width:0;height:0"> I have a forklift licence</label>
<label><input type=radio name=r style="display:none"> I do not</label></fieldset>
<p><label for=l1>Reason for leaving *</label><input id=l1></p><p><label for=l2>Reason for leaving *</label><input id=l2></p>
<p><label for=f>Photo *</label><input type=file id=f required></p>"""


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def red(path: Path) -> bool:
    """Is there a red frame in the picture?"""
    picture = Image.open(path).convert("RGB")
    return sum(n for n, (r, g, b) in picture.getcolors(1 << 24) if r > 180 and g < 90 and b < 90) > 200


def main() -> None:
    keep = sys.argv[sys.argv.index("--keep") + 1] if "--keep" in sys.argv else None
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name, sync_playwright() as p:
        pictures.FOLDER = Path(keep or name)
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route("**/*", lambda route: route.fulfill(body=FORM if route.request.url.endswith("form") else "<h1>Job</h1><iframe src=/form width=900 height=1900></iframe>", content_type="text/html"))
        report = Report(questions=[{"label": "Years of experience", "kind": "text"}, {"label": "Select one to submit.", "kind": "radio"},
                                   {"label": "Reason for leaving", "kind": "text", "nth": 2}], attention=[(PHOTO, "needs a file upload")])
        of = lambda label, nth=None: pictures.picture_of(URL, question_key(label, nth))
        set_parking(True)
        for where in ("form", "job"):
            page.goto(f"https://jobs.example.test/{where}")
            pictures.forget(URL)
            pictures.take(page.main_frame if where == "form" else page.frames[1], report, URL)
            got = [of("Years of experience"), of("Select one to submit."), of("Reason for leaving", 1), of("Reason for leaving", 2), of(PHOTO)]
            check(f"{where}: a picture of each, with a frame around it", [bool(g) and red(g) for g in got], [True] * 5)
            check(f"{where}: only a part of the page", all(Image.open(g).height < 720 for g in got), True)
            check(f"{where}: none of an answered question", of("Name"), None)
        pictures.take_page(page, URL)
        check("the page it is stuck on", bool(pictures.page_picture(URL)), True)
        if not keep:
            began = pictures.now() + 10   # a later try that has no questions
            pictures.after_try(page, URL, "error", began)
            check("a try that broke keeps the pictures of the questions before", bool(of(PHOTO)), True)
            pictures.forget(URL, before=began)
            check("a new try that parks throws the old ones away", (of(PHOTO), pictures.page_picture(URL)), (None, None))
            pictures.after_try(page, URL, "parked", pictures.now())
            check("and keeps its own", bool(pictures.page_picture(URL)), True)
            pictures.after_try(page, URL, "applied", pictures.now())
            check("applied: nothing is kept", pictures.folder_for(URL).exists(), False)
            set_parking(False)
            pictures.take(page.frames[1], report, URL)
            check("you are present: no pictures", pictures.folder_for(URL).exists(), False)
            page.close()
            set_parking(True)
            pictures.take(page.main_frame, report, URL)
            pictures.take_page(page, URL)
            check("a closed page stops nothing", (of(PHOTO), pictures.page_picture(URL)), (None, None))
        set_parking(None)
        browser.close()
    print("\nAll picture checks passed.")


if __name__ == "__main__":
    main()
