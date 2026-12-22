"""Checks the helper behind the Firefox extension. Run it:  python -m tests.autofill

No browser, no model, and your database, answers and key are not touched.
"""

import http.client
import json
import tempfile
import threading
from pathlib import Path

from autofill import fields_js
from autofill.find_job import find_job, link_keys
from autofill.plan import make_plan, read_fields
from autofill.server import Helper, load_key
from tests.form_filling import RESUME

JOB = {"title": "Tester", "company": "Acme", "job_url": "https://x.example/1", "description": "", "salary": "$50,000 - $60,000 a year"}


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def field(number: int, label: str, kind: str = "text", required: bool = True, **more) -> dict:
    return dict(dict(id=str(number), label=label, kind=kind, required=required, options=[], value=""), **more)


def plan(fields: list[dict], job: dict | None = JOB, learned: str = "{}", resume: dict = RESUME) -> tuple[dict, dict]:
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "learned.json"
        file.write_text(learned, encoding="utf-8")
        made = make_plan(fields, job, resume, file)
        assert file.read_text(encoding="utf-8") == learned, "nothing may be remembered"
    return ({f["label"]: f.get("value", f.get("index")) for f in made["fill"]}, {f["label"]: f["why"] for f in made["needs"]})


def answers() -> None:
    yes_no = ["Yes", "No"]
    fill, needs = plan([
        field(0, "First Name"), field(1, "Email", required=False), field(2, "Last Name", value="Smith"),
        field(3, "Are you legally authorized to work in the U.S.?", "radio", options=yes_no),
        field(4, "Will you require sponsorship?", "select", options=yes_no),
        field(5, "What is your favorite color?"), field(6, "Mobile Number", value="+1"),
        field(7, "I certify that this is true", "checkbox"), field(8, "Signature"), field(9, "Resume", "file"),
        field(10, "Signature list", "combobox"), field(11, "Subscribe", "checkbox", required=False), field(12, "Email address", max=5)])
    check("rules answer what they can", fill, {"First Name": "Jane", "Are you legally authorized to work in the U.S.?": 0,
                                               "Will you require sponsorship?": 1, "Mobile Number": "+1 757-555-0123"})
    check("the rest of the required ones is left to you", sorted(needs),
          sorted(["What is your favorite color?", "I certify that this is true", "Signature", "Resume", "Signature list", "Email address"]))
    check("a saved answer is used", plan([field(0, "Favorite color?")], learned='{"favorite color": "Blue"}')[0], {"Favorite color?": "Blue"})
    asks = [field(0, "What is your desired salary?"), field(1, "Have you ever worked for this company?", "radio", options=yes_no)]
    check("pay and past employers, for a job it knows", set(plan(asks)[0]), {a["label"] for a in asks})
    fill, needs = plan(asks, job=None, learned='{"what is your desired salary": "$1"}')
    check("not guessed for a job it doesn't know", (fill, len(needs)), ({}, 2))
    made = make_plan([field(0, "Social Security Number")], JOB, RESUME, _saved('{"social security number": "123456789"}'))["fill"][0]
    check("a social security number is filled but not shown", (made["value"], made["shown"]), ("123-45-6789", "(hidden, 9 digits)"))
    for bad in (None, [{}], [dict(id="x", kind="text")], [dict(id="1", kind="password")]):
        try:
            read_fields(bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad!r}")
    print("ok  a list that isn't one is refused")


def dropdowns() -> None:
    def ask(label: str, required: bool = True, **more) -> dict:
        return make_plan([field(0, label, "combobox", required, **more)], JOB, RESUME, Path("no such file"))
    check("a dropdown is opened first", ask("Country")["look"], dict(id="0", text=None))
    check("an optional one stays closed", ask("Country", False)["look"], None)
    seen = ask("Country", opened=True, options=["Canada", "United States"])
    check("then the choice is made", (seen["fill"][0]["option"], seen["look"]), ("United States", None))
    check("a town is searched for", ask("City", opened=True)["look"], dict(id="0", text="Norfolk"))
    towns = ["Norfolk, England, United Kingdom", "Norfolk, Virginia, United States"]
    found = ask("City", opened=True, searched={"Norfolk": towns})["fill"][0]
    check("the right one is chosen, with what to type for it", (found["option"], found["typed"]), (towns[1], "Norfolk"))
    made = ask("City", opened=True, searched={"Norfolk": towns[:1], "Norfolk, Virginia": []})
    check("the wrong one never is", (made["fill"], made["look"], len(made["needs"])), ([], None, 1))
    two = make_plan([field(0, "Country", "combobox"), field(1, "City", "combobox"), field(2, "First Name")], JOB, RESUME, Path("no such file"))
    check("one dropdown at a time, the rest is filled", (two["look"]["id"], [f["id"] for f in two["fill"]], two["needs"]), ("0", ["2"], []))
    resume = dict(RESUME, experience=[dict(company="Acme", role="Clerk", years="01/2020 - 02/2021"), dict(company="Beta", role="Cook", years="2019")])
    block = [field(0, "Company"), field(1, "Job Title"), field(2, "Start date")]
    button = dict(button=True, needed=False)
    check("a place for the second job is asked for", make_plan(block, JOB, resume, Path("no such file"), button)["add_job"], True)
    check("not without the button", make_plan(block, JOB, resume, Path("no such file"), dict(button=False))["add_job"], False)
    check("not on a form that doesn't ask", make_plan([field(0, "Email")], JOB, resume, Path("no such file"), button)["add_job"], False)


def _saved(text: str) -> Path:
    file = Path(tempfile.mkdtemp()) / "learned.json"
    file.write_text(text, encoding="utf-8")
    return file


def links() -> None:
    def same(a: str, b: str) -> bool:
        return bool(link_keys(a) & link_keys(b))
    check("Lever's form and posting", same("https://jobs.lever.co/acme/1a-2b/apply?lever-source=x", "https://jobs.lever.co/acme/1a-2b"), True)
    check("Ashby's form and posting", same("https://jobs.ashbyhq.com/acme/1a/application", "https://jobs.ashbyhq.com/acme/1a?utm_source=x"), True)
    check("a Greenhouse form inside the employer's page",
          same("https://boards.greenhouse.io/embed/job_app?for=acme&token=123", "https://acme.example/careers?gh_jid=123"), True)
    check("another job of that employer", same("https://jobs.lever.co/acme/1a", "https://jobs.lever.co/acme/2b"), False)
    check("two jobs that differ in the query", same("https://a.example/job?id=1", "https://a.example/job?id=2"), False)
    check("a front page is no job", (link_keys("https://acme.example/"), link_keys("about:blank"), link_keys(None)), (set(), set(), set()))


def lookup() -> None:
    import autofill.find_job as module
    from db.active_profile import select_profile
    from db.engine import get_engine, session_scope
    from db.models import Job
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        db = str(Path(folder) / "jobs.sqlite")
        select_profile(db_path=db)
        with session_scope(db) as s:
            for n, link in ((1, "https://jobs.lever.co/acme/1a"), (2, "https://jobs.lever.co/acme/2b"), (3, "https://jobs.lever.co/acme/2b")):
                s.add(Job(job_url=f"https://www.linkedin.com/jobs/view/{n}", apply_url=link, title=f"Job {n}", company="Acme"))
        found = module.find_job(["https://jobs.lever.co/acme/1a/apply"], db)
        check("the job is found by its employer's link", found and found["title"], "Job 1")
        check("two jobs with one link: not guessed", find_job(["https://jobs.lever.co/acme/2b/apply"], db), None)
        check("an unknown page", find_job(["https://other.example/job/5"], db), None)
        get_engine(db).dispose()


def server() -> None:
    with tempfile.TemporaryDirectory() as folder:
        key = load_key(Path(folder) / "key.txt")
        check("the key is kept", load_key(Path(folder) / "key.txt"), key)
    helper = Helper(lambda asked: {"got": asked}, "admin", key, port=0)
    threading.Thread(target=helper.serve_forever, daemon=True).start()
    port = helper.server_address[1]

    def request(method: str, path: str, body: str | None = None, **headers) -> tuple[int, dict]:
        line = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        line.request(method, path, body, {k.replace("_", "-"): v for k, v in headers.items()})
        reply = line.getresponse()
        assert reply.getheader("Access-Control-Allow-Origin") is None
        return reply.status, json.loads(reply.read())

    check("it only listens on this computer", helper.server_address[0], "127.0.0.1")
    check("with the key", request("GET", "/status", X_Autofill_Key=key), (200, {"app": "hanapply", "profile": "admin"}))
    check("without the key", request("GET", "/status")[0], 403)
    check("with another key", request("GET", "/status", X_Autofill_Key="nope")[0], 403)
    check("from a website, even with the key", request("GET", "/status", X_Autofill_Key=key, Origin="https://evil.example")[0], 403)
    check("under another name", request("GET", "/status", X_Autofill_Key=key, Host="evil.example")[0], 403)
    check("a form", request("POST", "/answers", '{"url": "x"}', X_Autofill_Key=key), (200, {"got": {"url": "x"}}))
    check("nonsense", request("POST", "/answers", "nonsense", X_Autofill_Key=key)[0], 400)
    try:
        Helper(None, "admin", key, port=port)
        raise AssertionError("a second helper started on the same port")
    except OSError:
        print("ok  a second helper is refused")
    helper.shutdown()
    helper.server_close()


def main() -> None:
    answers()
    dropdowns()
    links()
    lookup()
    server()
    check("the extension's scanner is up to date (python -m autofill.fields_js)", fields_js.FILE.read_text(encoding="utf-8"), fields_js.text())
    print("\nAll helper checks passed.")


if __name__ == "__main__":
    main()
