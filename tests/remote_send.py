"""Checks remote/send_one.py on made-up forms: Submit is clicked only after that very form was approved. Run it:  python -m tests.remote_send

Nothing is sent: the pages are written here, the model is never called and the database is a temporary one.
"""

import sys
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from applying import question_pictures
import applying.one_job as one_job
import applying.sites.standard_form as standard_form
import remote.send_one as send_one
from applying.answers.engine import Answerer
from applying.sign_in import mark
from db import remote as db_remote
from db.apply_queries import parked_jobs
from db.engine import get_engine, session_scope
from db.models import Job
from db.writes import init_db, record_application, record_parked
from remote import settings
from runtime.run_mode import set_approving, set_full_auto, set_parking
from tests.form_filling import RESUME, _documents

URL = "https://jobs.example.test/"
FORM = """<label for=n>Full Name *</label><input type=text id=n><label for=e>Email *</label><input type=email id=e>
<label for=w>Why this job? *</label><textarea id=w></textarea><label for=p>Parking space number *</label><input type=text id=p>"""
DONE = "document.body.innerHTML = '<h1>Thank you for applying</h1><p>Your application has been received.</p>'"
PAGES = {
    "one": FORM + f"<div style='height:5000px'></div><button onclick=\"fetch('/sent'); {DONE}\">Submit application</button>",
    "two": f"""<div id=app>{FORM}<button onclick="app.innerHTML = document.getElementById('second').innerHTML">Next</button></div>
        <template id=second><label for=z>Zip code *</label><input type=text id=z><label for=c>City *</label><input type=text id=c><label for=m>Email *</label>
        <input type=email id=m><button onclick="fetch('/sent'); {DONE}">Submit application</button></template>""",
    "boxed": FORM.split("<label for=p>")[0] + f"<label><input type=checkbox id=b required> I can lift 50 lbs *</label><button onclick=\"fetch('/sent'); {DONE}\">Submit application</button>",
    "silent": FORM + "<button onclick=\"fetch('/sent')\">Submit application</button>",
    "picky": FORM + f"""<label for=ph>Phone</label><input type=tel id=ph><p id=err></p><button onclick="fetch('/sent');
        if (ph.value) {{ {DONE} }} else {{ err.textContent = 'Phone can\\'t be blank'; ph.required = true }}">Submit application</button>""",
    "nobutton": FORM + "<button>Save draft</button>",
    "send": FORM + f"<div style='height:3000px'></div><button onclick=\"fetch('/wrong')\">Save draft</button><button disabled>Check</button><button id=go onclick=\"fetch('/sent'); {DONE}\">Send</button>",
    "upload": FORM + f"<label for=r>Resume *</label><input type=file id=r required><label for=v>Photo of you *</label><input type=file id=v required><button onclick=\"fetch('/sent'); {DONE}\">Submit application</button>",
    "code": FORM + "<button onclick=\"fetch('/sent'); document.body.innerHTML = '<p>Enter the security code we sent to your email</p><input type=text>'\">Submit application</button>",
    "signin": f"""<div id=app><p>Welcome</p><input type=text id=u><input type=password id=pw></div>
        <template id=second>{FORM}<button onclick="fetch('/sent'); {DONE}">Submit application</button></template>""",
    "twobuttons": FORM + "<button>Submit</button><button>Submit application</button>",
}


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def main() -> None:
    only = sys.argv[1:]   # names of checks to run; none = all
    standard_form.review_page = lambda frame, answerer, report: report.doubts.append(("Email", "review: is this right?"))
    set_full_auto(True)
    set_approving(True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name, sync_playwright() as p:
        question_pictures.FOLDER = Path(name) / "pictures"
        base, db = Path(name), str(Path(name) / "jobs.sqlite")
        init_db(db)
        files = _documents(name)
        one_job.load_resume, one_job.document_files = lambda: RESUME, lambda job: files
        one_job.job_folder = send_one.job_folder = lambda job: base / "job"
        import applying.submit.submit_flow as submit_flow
        import applying.submit.click as click
        submit_flow.job_folder = lambda job: base / "job"
        submit_flow.SUBMIT_CONFIRM_WAIT_SECONDS = 2
        (base / "job").mkdir()
        send_one.CHECK_STILL_OPEN = False
        send_one.mark = lambda url: mark(url, db_path=db)
        send_one.target_for = lambda job: (job["job_url"], job["ats"], None)
        send_one.parked = lambda app_id: db_remote.parked(app_id, db)
        send_one.parked_jobs = lambda url: parked_jobs(url, db)
        send_one.record_parked = lambda *a, **k: record_parked(*a, **k, db_path=db)
        send_one.record_application = click.record_application = lambda *a, **k: record_application(*a, **k, db_path=db)
        send_one.daily_limits.record_apply = lambda *a: None
        tracked = []
        send_one.tracking.log_applied = lambda url, **more: tracked.append(url)
        one_job.Answerer = lambda resume, job, ask: Answerer(resume, job, ask=ask, learned_file=base / "learned.json", ask_unknown=True,
                                                             drafter=lambda q: "A long draft. " * 12)
        browser = p.chromium.launch(headless=True)
        number = [0]

        def attempt(kind: str, reply, given=True, ats="adp", minutes=0.4, helper=lambda state, folder: "stop", in_browser="", picker=lambda state: "stop", help_minutes=0.4, sign_in=True, answers=lambda state, app_id: "stop"):
            """One parked job, filled; reply(state, folder, url) plays the bot once the form waits. -> (result, status, Submit clicks, state)"""
            number[0] += 1
            url, folder, sent, seen = f"{URL}{number[0]}", base / str(number[0]), [], {}
            with session_scope(db) as s:
                s.add(Job(job_url=url, title="Tester", company="Acme"))
            record_parked(url, "unknown required question", ats=ats, db_path=db)
            app_id = next(j["id"] for j in db_remote.parked(db_path=db) if j["job_url"] == url)
            if given:
                db_remote.save_given(app_id, "parking space number", "12", db)
            context = browser.new_context()
            context.route("**/*", lambda route: (sent.append(1) if route.request.url.endswith("/sent") else None,
                                                 route.fulfill(body=PAGES[kind], content_type="text/html")))

            def bot() -> None:
                end, helped = time.time() + 60, set()
                while time.time() < end and not seen.get("over"):
                    state = settings.read("state.json", folder)
                    if state.get("state") == "help" and state["token"] not in helped:
                        helped.add(state["token"])
                        seen.setdefault("help", []).append((state["reason"], state["sent"], len(state["shots"])))
                        word = helper(state, folder)
                        if word:   # None = you don't answer
                            settings.write("reply.json", {"token": state["token"], "say": word}, folder)
                    if state.get("state") == "questions" and state["token"] not in helped:
                        helped.add(state["token"])
                        seen.setdefault("questions", []).append([q["label"] for q in db_remote.parked(app_id, db)[0]["questions"]])
                        word = answers(state, app_id)
                        if word:
                            settings.write("reply.json", {"token": state["token"], "say": word}, folder)
                    if state.get("state") == "choose" and state["token"] not in helped:
                        helped.add(state["token"])
                        seen.setdefault("choose", []).append(state)
                        settings.write("reply.json", {"token": state["token"], "say": picker(state)}, folder)
                    if state.get("state") == "waiting" and state["token"] not in helped:
                        helped.add(state["token"])
                        seen.update(state)
                        reply(state, folder, url)
                    time.sleep(0.05)
            thread = threading.Thread(target=bot)
            thread.start()
            if in_browser:   # what you do in the window before you tap Done
                asks, real = send_one.Approval.wait, send_one.Approval.wait

                def wait(self, how_long):
                    if self.token and settings.read("state.json", self.folder).get("state") == "help":
                        self.page.evaluate(in_browser)
                    return real(self, how_long)
                send_one.Approval.wait = wait
            try:
                result = send_one.send(app_id, lambda: context, folder, minutes, help_minutes, sign_in)
            finally:
                if in_browser:
                    send_one.Approval.wait = asks
            seen["over"] = True
            thread.join()
            return result, db_remote.parked(app_id, db)[0], len(sent), seen, folder

        def say(approve, token=None):
            return lambda state, folder, url: settings.write("reply.json", {"token": token or state["token"], "say": approve}, folder)

        def approved() -> None:
            for kind, ats in (("one", "greenhouse"), ("two", "adp")):
                result, job, sent, seen, folder = attempt(kind, say("yes"), ats=ats)
                check(f"{kind}: approved, so it is submitted once and recorded", (result["result"], job["status"], sent), ("applied", "applied", 1))
                answers = {a["label"]: a["value"] for a in seen["answers"]}
                check(f"{kind}: you saw your answer and the whole draft", (answers["Parking space number"], answers["Why this job?"]), ("12", ("A long draft. " * 12).strip()
                      if not answers["Why this job?"].endswith(" ") else "A long draft. " * 12))
                check(f"{kind}: and what to look at", [why.split(":")[0] for _l, why in seen["doubts"]][:2], ["drafted by the model", "review"])
                check(f"{kind}: and pictures of every page", (all((folder / s).stat().st_size > 1000 for s in seen["shots"]), len(seen["shots"])), (True, 3 if kind == "one" else 2))
                check(f"{kind}: the page after Submit is kept", bool(result["after"]), True)
            check("both are tracked", len(tracked), 2)

        def refused() -> None:
            result, job, sent, _seen, _f = attempt("one", say("no"))
            check("not approved: nothing is submitted, it stays parked", (result["result"], job["status"], sent), ("not-sent", "parked", 0))
            result, job, sent, _seen, _f = attempt("one", say(True))
            check("only a real yes counts", (result["result"], job["status"], sent), ("not-sent", "parked", 0))

        def silence() -> None:
            result, job, sent, _seen, _f = attempt("one", lambda *a: None, minutes=0.03)
            check("no answer in time: nothing is submitted", (result["result"], "no answer" in result["detail"], job["status"], sent), ("not-sent", True, "parked", 0))
            result, job, sent, _seen, _f = attempt("one", say("yes", "an-older-token"), minutes=0.03)
            check("an approval of another try doesn't count", (result["result"], job["status"], sent), ("not-sent", "parked", 0))

        def elsewhere() -> None:
            def skip_then_approve(state, folder, url):
                record_application(url, "applied", db_path=db)
                say("yes")(state, folder, url)
            result, job, sent, _seen, _f = attempt("one", skip_then_approve)
            check("already applied to meanwhile: not sent twice", (result["result"], job["status"], sent), ("not-sent", "applied", 0))

        def unfinished() -> None:
            result, job, sent, seen, _f = attempt("one", say("yes"), given=False)
            check("a question without an answer: you aren't asked to approve, it parks with the question",
                  (result["result"], "token" in seen, [q["label"] for q in job["questions"]][0], sent), ("parked", False, "Parking space number", 0))
            for kind in ("nobutton", "twobuttons"):
                result, job, sent, seen, _f = attempt(kind, say("yes"), ats="greenhouse")
                check(f"{kind}: you aren't asked, nothing is clicked", (result["result"], "token" in seen, job["reason"], sent), ("parked", False, "Submit button not found", 0))

        def questions() -> None:
            def answer(value, key="parking space number"):
                def give(state, app_id):
                    db_remote.save_given(app_id, key, value, db)
                    return "go"
                return give
            for kind in ("one", "two"):
                result, job, sent, seen, folder = attempt(kind, say("yes"), given=False, ats="greenhouse" if kind == "one" else "adp", answers=answer("7"))
                check(f"{kind}: a question: asked while the form stays open, then it goes on from there", (seen["questions"], result["result"], job["status"], sent), ([["Parking space number"]], "applied", "applied", 1))
                shown = {a["label"]: (a["value"], a["page"]) for a in seen["answers"]}
                check(f"{kind}: your answer is in, nothing was typed twice", (shown["Parking space number"], len([a for a in seen["answers"] if a["label"] == "Full Name"])), (("7", 1), 1))
                check(f"{kind}: one set of pictures per page", (len(seen["shots"]), all((folder / s).stat().st_size > 1000 for s in seen["shots"])), (3 if kind == "one" else 2, True))
                if kind == "two":
                    check("two: the next page is still page 2", shown["City"][1], 2)
            result, job, sent, seen, _f = attempt("boxed", say("yes"), given=False, answers=answer("Yes", "i can lift 50 lbs"))
            check("a required box is asked too", (seen["questions"], result["result"], sent), ([["I can lift 50 lbs"]], "applied", 1))
            for word, flags in (("stop", (True, False)), ("drop", (False, True)), (None, (False, False))):
                result, job, sent, seen, _f = attempt("one", say("yes"), given=False, answers=lambda *a: word, help_minutes=0.4 if word else 0.03)
                check(f"asked, and you say {word}: parked with the question", (result["result"], [q["label"] for q in job["questions"]], result["later"], result["skip"], sent), ("parked", ["Parking space number"], *flags, 0))

            def closed(self, minutes):
                raise RuntimeError("Target page, context or browser has been closed")
            real, send_one.Approval.wait = send_one.Approval.wait, closed
            try:
                result, job, sent, seen, _f = attempt("one", say("yes"), given=False)
            finally:
                send_one.Approval.wait = real
            check("you closed the window while it asked: the question is kept", (job["reason"], [q["label"] for q in job["questions"]], sent), ("unknown required question", ["Parking space number"], 0))
            clock = send_one.Approval("x", base, 1, 1)
            rounds, changes = [], iter([{}, {"a": "1"}, {"a": "1", "b": "2"}, {"a": "1", "b": "2"}])
            clock.wait = lambda minutes: rounds.append(minutes)
            check("while you keep answering, it keeps waiting", (clock.reply_to_help(lambda: next(changes)), len(rounds)), (None, 3))

        def yourself() -> None:
            result, job, sent, seen, _f = attempt("code", say("yes"), helper=lambda *a: "hand")
            check("a bot check or code after Submit: you send it yourself", (result["result"], job["reason"], job["by_hand"], sent), ("parked", "you send it yourself", True, 1))
            result, job, sent, seen, _f = attempt("signin", say("yes"), helper=lambda *a: "hand")
            check("a page that needs you: the same", (result["result"], job["reason"], job["by_hand"], sent), ("parked", "you send it yourself", True, 0))
            result, job, sent, seen, _f = attempt("one", say("handsend"))
            check("the filled form: not submitted, yours to send", (result["result"], job["reason"], job["by_hand"], "token" in seen, sent), ("parked", "you send it yourself", True, True, 0))
            result, job, sent, seen, _f = attempt("one", say("yes"), given=False, answers=lambda *a: "hand")
            check("asked a question: the same, and the question is kept", (job["reason"], job["by_hand"], [q["label"] for q in job["questions"]], sent), ("you send it yourself", True, ["Parking space number"], 0))
            check("the others aren't marked", db_remote.parked(attempt("one", say("no"))[1]["id"], db)[0]["by_hand"], False)

        def pick() -> None:
            number = lambda words: lambda state: next(str(b["n"]) for b in state["buttons"] if b["text"] == words)
            result, job, sent, seen, folder = attempt("send", say("yes"), picker=number("Send"))
            asked = seen["choose"]
            check("no Submit button: you see the buttons there are", [[(b["text"], b["enabled"]) for b in s["buttons"]] for s in asked], [[("Save draft", True), ("Check", False), ("Send", True)]])
            check("with a picture of where they are", [(folder / s).stat().st_size > 1000 for s in asked[0]["shots"]], [True])
            check("the one you pick is named before you approve, then pressed once", (seen["button"], result["result"], job["status"], sent), ("Send (number 3)", "applied", "applied", 1))
            result, job, sent, seen, _f = attempt("send", say("no"), picker=number("Send"))
            check("picked but not approved: nothing is pressed", ("token" in seen, result["result"], sent), (True, "not-sent", 0))
            result, job, sent, seen, _f = attempt("send", say("yes"), picker=number("Check"))
            check("a greyed out button can't be picked", ("token" in seen, job["reason"], sent), (False, "Submit button not found", 0))
            turns = iter(["go", "stop"])
            result, job, sent, seen, _f = attempt("send", say("yes"), picker=lambda state: next(turns))
            check("look again: you are asked again", (len(seen["choose"]), result["result"], sent), (2, "parked", 0))
            result, job, sent, seen, _f = attempt("twobuttons", say("no"), picker=lambda state: "2")
            check("two Submit buttons: you say which", (seen["button"], result["result"]), ("Submit application (number 2)", "not-sent"))
            real = send_one.Approval.__call__

            def changes(self, page, pages):
                answer = real(self, page, pages)
                page.evaluate("document.getElementById('go').textContent = 'Send and pay'")
                return answer
            send_one.Approval.__call__ = changes
            try:
                result, job, sent, _seen, _f = attempt("send", say("yes"), picker=number("Send"))
            finally:
                send_one.Approval.__call__ = real
            check("the button changed after you approved: nothing is pressed", (result["result"], "has changed" in result["detail"], job["status"], sent), ("parked", True, "parked", 0))

        def unconfirmed() -> None:
            result, job, sent, seen, _f = attempt("silent", say("yes"))
            check("no confirmation page, and you say it didn't go through: parked, never applied", (result["result"], job["status"], sent), ("parked", "parked", 1))
            check("you were asked, and said later", ([h[:2] for h in seen["help"]], result["later"]), ([("no confirmation after Submit", True)], True))
            for word, wanted in (("sent", ("applied", "applied")), (None, ("submitted-unverified", "submitted-unverified"))):
                result, job, sent, seen, _f = attempt("silent", say("yes"), helper=lambda *a: word, help_minutes=0.4 if word else 0.03)
                check(f"no confirmation, and you say {word}", (result["result"], job["status"], sent), (*wanted, 1))

        def rejected() -> None:
            asked = []

            def yes(state, folder, url):
                asked.append({a["label"]: a["value"] for a in state["answers"]})
                say("yes")(state, folder, url)
            result, job, sent, seen, _f = attempt("picky", yes, helper=lambda *a: "go")
            check("a field was missing: it is filled, you approve again, and it is sent", ([h[:2] for h in seen["help"]], ["Phone" in a for a in asked], result["result"], job["status"], sent),
                  ([("the site rejected the submission", True)], [False, True], "applied", "applied", 2))
            turns = iter(["yes", "no"])
            result, job, sent, seen, _f = attempt("picky", lambda state, folder, url: say(next(turns))(state, folder, url), helper=lambda *a: "go")
            check("not approved the second time: it isn't pressed again", (result["result"], job["status"], sent), ("not-sent", "parked", 1))
            for word, flags in (("stop", (True, False)), ("drop", (False, True)), (None, (False, False))):
                result, job, sent, seen, _f = attempt("picky", say("yes"), helper=lambda *a: word, help_minutes=0.4 if word else 0.03)
                check(f"rejected, and you say {word}", (result["result"], job["status"], result["later"], result["skip"], sent), ("parked", "parked", *flags, 1))

        def sign_in() -> None:
            enter = "app.innerHTML = document.getElementById('second').innerHTML"
            result, job, sent, seen, _f = attempt("signin", say("yes"), helper=lambda *a: "go", in_browser=enter)
            check("a sign-in page: it waits for you with a picture, then fills the form and asks", (seen["help"], "token" in seen, result["result"], sent),
                  ([("sign-in needed", False, 1)], True, "applied", 1))
            result, job, sent, seen, _f = attempt("signin", say("yes"))
            check("you stop: it stays parked", (result["result"], job["status"], job["reason"], "token" in seen), ("parked", "parked", "sign-in needed", False))
            result, job, sent, seen, _f = attempt("signin", say("yes"), helper=lambda *a: "sent")
            check("you submitted it yourself: recorded, nothing is pressed", (result["result"], job["status"], sent), ("applied", "applied", 0))
            result, job, sent, seen, _f = attempt("signin", say("yes"), sign_in=False)
            check("nobody knew it needed a sign-in: set aside at once, without asking", (result["result"], job["reason"], job["sign_in"], seen.get("help"), sent), ("parked", "sign-in needed", True, None, 0))

            def closed(self, minutes):
                raise RuntimeError("Target page, context or browser has been closed")
            real, send_one.Approval.wait = send_one.Approval.wait, closed
            try:
                result, job, sent, seen, _f = attempt("signin", say("yes"))
            finally:
                send_one.Approval.wait = real
            check("you closed the window there: it still counts as a sign-in job", (job["reason"], job["sign_in"]), ("error while filling", True))

        def missing() -> None:
            result, job, sent, seen, _f = attempt("upload", say("no"), helper=lambda *a: "go")
            check("the attached file is there for you to open", [Path(d).name for d in seen["documents"]], ["resume.docx"])
            check("a field it can't fill: you fix it, then see the form", ([h[0] for h in seen["help"]], any("you said it is done" in why for _l, why in seen["doubts"]), sent),
                  (["fields need you"], True, 0))
            check("Don't submit is told apart from no answer", (result["result"], result["declined"]), ("not-sent", True))

        def code() -> None:
            for say_after, wanted in (("sent", ("applied", "applied")), ("stop", ("parked", "parked"))):
                result, job, sent, seen, _f = attempt("code", say("yes"), helper=lambda *a: say_after)
                check(f"a security code after Submit, then you say {say_after}", (result["result"], job["status"], [h[1] for h in seen["help"]], sent), (*wanted, [True], 1))

        checks = [approved, refused, silence, elsewhere, unfinished, questions, yourself, pick, unconfirmed, rejected, sign_in, missing, code]
        try:
            for one in checks:
                if not only or one.__name__ in only:
                    one()
        finally:
            browser.close()
            set_approving(False)
            set_full_auto(False)
            set_parking(None)
            get_engine(db).dispose()
    print("\nAll remote send checks passed.")


if __name__ == "__main__":
    main()
