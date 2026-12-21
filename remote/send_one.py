"""Fills one parked job again, shows it to you in Discord, and clicks Submit only after you approve that exact try.

The Discord bot starts it as a program of its own:  python -m remote.send_one APPLICATION_ID --profile NAME
They talk through two small files in data/remote/APPLICATION_ID/:

    state.json    written here: "filling", "questions" (it waits for your answers, which the bot saves in the database),
                  "help" (a page needs you), "choose" (which button submits?), "waiting" (with the
                  screenshots and answers), "done"
    reply.json    written by the bot when you tap a button: {"token", "say"}   say: yes | no, or go | stop | sent | drop for
                  help and questions, or the number of the button you picked

Every question to you has a new random token, so a tap on an older message can't approve a newer form. No reply within
REMOTE_APPROVAL_MINUTES, a reply with another token, or a crash all mean the same: nothing is submitted.
"""

import argparse
import secrets
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import config.apply_settings as _cfg
import db.tracking as tracking
from applying.answers.learned import load_learned
from applying.browser import open_profile
from applying.terminal import print_report
from applying.links.employer_links import target_for
from applying.one_job import apply_to_job, check_open
from applying.park_reasons import Blocked, BY_HAND, FIELDS_NEED_YOU, FILL_ERROR, NoAnswer, SentByYou, UNKNOWN_QUESTION, set_helper, SIGN_IN, SUBMIT_NO_BUTTON, TRY_AGAIN
from applying.sign_in import mark
from applying.report import open_questions
from applying.submit.find_button import set_picked
from config.apply_settings import CHECK_STILL_OPEN
from db.active_profile import active_profile_name, select_profile
from db.apply_queries import parked_jobs
from db.remote import parked
from db.writes import init_db, record_application, record_parked
from documents.naming import job_folder
from remote import inbox, settings
from remote.button_pictures import find_buttons, take_pictures
from runtime import daily_limits, run_lock, run_log
from runtime.exit_codes import EXIT_LOCKED, EXIT_STOPPED
from runtime.run_mode import set_approving, set_full_auto
from sheet.auto_sync import auto_sync
from views import ui

FOLDER = settings.DATA / "remote"
SLICE, TALLEST, MOST_SHOTS = 2000, 12000, 8   # a long page becomes several pictures


def folder_for(app_id: int) -> Path:
    return FOLDER / str(app_id)


def take_shots(page, folder: Path, name: str) -> list[str]:
    """Pictures of the whole page, top to bottom. Empty if the page can't be pictured (the answers are still listed)."""
    files = []
    try:
        width, height = page.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.scrollHeight]")
        for part, top in enumerate(range(0, min(max(height, 1), TALLEST), SLICE), 1):
            path = folder / f"{name}_{part}.jpg"
            page.screenshot(path=str(path), full_page=True, type="jpeg", quality=70, timeout=15000,
                            clip={"x": 0, "y": top, "width": max(width, 1), "height": min(SLICE, height - top)})
            files.append(path.name)
    except Exception as e:
        run_log.log("REMOTE", "no screenshot", error=type(e).__name__)
    return files


def answer_list(pages: list) -> list[dict]:
    """Every answer on every page, in full."""
    found = []
    number = 1
    for report in pages:
        full = {e["label"]: e.get("shown", e["value"]) for e in report.entries}
        found += [dict(page=number, label=label, value=full.get(label, value), source=source) for label, value, source in report.filled]
        found += [dict(page=number, label="File attached", value=name, source="file") for name in report.uploaded]
        number += not report.again   # the same page, filled once more after your answers
    return found


def show_window(page) -> None:
    """Bring the browser window to the front: it may have started minimized."""
    try:
        cdp = page.context.new_cdp_session(page)
        window = cdp.send("Browser.getWindowForTarget")["windowId"]
        cdp.send("Browser.setWindowBounds", {"windowId": window, "bounds": {"windowState": "normal"}})
        page.bring_to_front()
    except Exception as e:
        run_log.log("REMOTE", "window not shown", error=type(e).__name__)


class Approval:
    """Shows a form to you and waits for your answer: before the Submit click (called by apply_to_job), and where a page
    needs you (help, called through applying.park_reasons.get_help)."""

    def __init__(self, app_id: int, folder: Path, minutes: float, help_minutes: float = 30, sign_in: bool = True):
        self.sign_in = sign_in   # you know this job needs a sign-in, so you are asked for it. False = set the job aside instead
        self.app_id, self.folder, self.minutes, self.help_minutes = app_id, folder, minutes, help_minutes
        self.token, self.shots, self.why_not, self.declined = "", [], "you didn't approve it", False
        self.later = self.skip = self.by_hand = False   # you said: keep it for later, skip the job for good, or you send it yourself
        self.page = None    # the tab the filler works in
        self.picked = ""    # what the button you picked as Submit says

    def wait(self, minutes: float) -> str | None:
        """Your reply to the question with the current token, or None when the time is up."""
        until = time.time() + minutes * 60
        while time.time() < until:
            reply = settings.read("reply.json", self.folder)
            if reply.get("token") == self.token:
                return str(reply.get("say"))
            self.page.wait_for_timeout(500)
        return None

    def new_page(self, context):
        self.page = context.new_page()
        return self.page

    def help(self, reason: str, detail: str, sent: bool) -> bool:
        """A page needs you: show it here and on Discord, and wait. True = go on from what is in the browser now; after Submit
        (sent) that means it wasn't sent, and the form is filled and shown to you again. Raises NoAnswer when the time is up."""
        if reason == SIGN_IN:
            mark(next(iter(parked(self.app_id)))["job_url"])   # now, because closing the window ends the try with another reason
            if not self.sign_in and not sent:
                raise Blocked(reason, detail)
        show_window(self.page)
        picture = self.folder / f"help_{secrets.token_hex(3)}.jpg"
        try:
            self.page.screenshot(path=str(picture), type="jpeg", quality=70, timeout=15000)
        except Exception as e:
            run_log.log("REMOTE", "no screenshot", error=type(e).__name__)
        ui.tag("DISCORD", f"This page needs you: {reason}{f' ({detail})' if detail else ''}. Fix it in the browser, then tap the button in Discord.", "warn")
        self.token = secrets.token_hex(8)
        self.state("help", reason=reason, detail=detail, sent=sent, address=self.page.url.split("?")[0].split("#")[0][:500], shots=[picture.name] if picture.exists() else [],
                   until=time.time() + self.help_minutes * 60)
        say = self.reply_to_help()
        if say is None:
            raise NoAnswer(reason, detail)
        if say != "go" or (sent and reason not in TRY_AGAIN):
            return False
        if sent:
            job = next(iter(parked(self.app_id)))
            record_parked(job["job_url"], reason, detail)   # you said it wasn't sent: it can be approved again
            self.shots = []
        self.follow_tab()
        return True

    def questions(self, report, answerer) -> bool:
        """The page has questions nothing could answer: ask you in Discord while it stays open. True = fill it again.
        Raises Blocked when you say later or skip, or don't answer in time: the questions stay with the parked job."""
        found = open_questions([report])
        job = next(iter(parked(self.app_id)))
        items = inbox.questions({**job, "questions": found}, answerer.learned_file)
        if inbox.next_open(items) is None:
            if not report.questions:
                return False   # nothing to ask about
            detail = "; ".join(" ".join(q["label"].split())[:80] for q in report.questions)[:300]   # not one for Discord, or your answer didn't fit in the form
            if not self.help(FIELDS_NEED_YOU, detail, False):
                raise Blocked(UNKNOWN_QUESTION, detail)
        else:
            detail = "; ".join(" ".join(i["label"].split())[:120] for i in items if i["here"] and i["answer"] is None)[:400]
            record_parked(job["job_url"], UNKNOWN_QUESTION, detail, questions=found)
            ui.tag("DISCORD", "This page has questions for you. Answer them in Discord: the form stays open and goes on from here.", "warn")
            self.token = secrets.token_hex(8)
            self.state("questions")
            try:
                say = self.reply_to_help(lambda: parked(self.app_id)[0]["given"])   # as long as you keep answering, it keeps waiting
            except Exception as e:   # you closed the window
                if isinstance(e, SentByYou):
                    raise
                run_log.log("REMOTE", "window gone while asking", error=type(e).__name__)
                raise Blocked(UNKNOWN_QUESTION, detail) from e
            if say != "go":
                raise (NoAnswer if say is None else Blocked)(UNKNOWN_QUESTION, detail)
        answerer.job["given"] = parked(self.app_id)[0]["given"]
        answerer.learned = load_learned(answerer.learned_file)
        if self.shots:
            self.shots.pop()   # the page gets a new picture
        return True

    def reply_to_help(self, renewed=lambda: None) -> str | None:
        """Your reply, or None when the time is up. The time starts again when renewed() has changed."""
        before = renewed()
        while True:
            say, now = self.wait(self.help_minutes), renewed()
            if say is not None or now == before:
                break
            before = now
        run_log.log("REMOTE", "help answered", application=self.app_id, say=say)
        self.token = ""
        self.state("filling")
        if say == "sent":
            raise SentByYou()
        self.later, self.skip, self.by_hand = say == "stop", say == "drop", say == "hand"
        return say

    def follow_tab(self) -> None:
        newest = self.page.context.pages[-1]
        if newest is not self.page and newest.url.startswith(("http://", "https://")):   # you ended up in another tab: follow it
            address = newest.url
            newest.close()
            self.page.goto(address, wait_until="domcontentloaded")

    def pick_button(self, page, detail: str) -> bool:
        """No clear Submit button: show you the page's buttons, so you can say which one it is. True = you picked one (it is
        only pressed after you approve the form), False = look at the page again. Raises Blocked when you stop or don't answer."""
        set_picked()
        self.picked = ""
        show_window(page)
        buttons = find_buttons(page)
        shots = take_pictures(page, buttons, self.folder, f"buttons_{secrets.token_hex(3)}")
        ui.tag("DISCORD", f"Submit button not found ({detail}). Pick it in Discord, where you see the page's {len(buttons)} button(s).", "warn")
        self.token = secrets.token_hex(8)
        self.state("choose", reason=SUBMIT_NO_BUTTON, detail=detail, sent=False, shots=shots, until=time.time() + self.help_minutes * 60,
                   buttons=[{k: b[k] for k in ("n", "text", "enabled")} for b in buttons])
        say = self.reply_to_help()
        if say == "go":
            self.follow_tab()
            return False
        button = next((b for b in buttons if str(b["n"]) == say and b["enabled"]), None)
        if button is None:
            raise Blocked(SUBMIT_NO_BUTTON, detail)
        try:
            set_picked(page, button["element"])
            self.picked = f"{button['text'] or '(no text)'} (number {button['n']})"   # two buttons can say the same
        except Exception as e:   # the page drew itself again while you were choosing: you see it once more
            run_log.log("SUBMIT", "picked button is gone", error=type(e).__name__)
            return self.pick_button(page, "the button you picked has changed or is gone")
        ui.tag("DISCORD", f"You picked {self.picked}. It is pressed only after you approve the form.", "ok")
        return True

    def state(self, state: str, **more) -> None:
        settings.write("state.json", {"token": self.token, "state": state, **more}, self.folder)

    def page_filled(self, page) -> None:
        self.shots.append(take_shots(page, self.folder, f"page{len(self.shots) + 1}"))

    def __call__(self, page, pages: list) -> bool:
        if self.shots:
            self.shots[-1] = take_shots(page, self.folder, f"page{len(self.shots)}") or self.shots[-1]   # as it is right now
        shots = [name for group in self.shots for name in group]
        ui.tag("DISCORD", "The form is filled. Waiting for your approval in Discord.", "ok")
        self.token = secrets.token_hex(8)
        until = time.time() + self.minutes * 60
        self.state("waiting", shots=shots[-MOST_SHOTS:], left_out=max(0, len(shots) - MOST_SHOTS), answers=answer_list(pages), button=self.picked,
                   documents=list(dict.fromkeys(str(Path(d).resolve()) for report in pages for d in report.documents)),
                   doubts=[[label, why] for report in pages for label, why in report.doubts], until=until)
        run_log.log("REMOTE", "waiting for approval", application=self.app_id, minutes=self.minutes)
        say = self.wait(self.minutes)
        self.token = ""
        self.state("submitting" if say == "yes" else "filling")
        run_log.log("REMOTE", "approval", application=self.app_id, say=say)
        if say is None:
            self.why_not = f"no answer within {self.minutes:g} minutes"
        elif say != "yes":
            self.declined, self.by_hand = True, say == "handsend"
        elif next((j["status"] for j in parked(self.app_id)), None) != "parked":
            self.why_not = "the job was handled somewhere else meanwhile"
        else:
            return True
        return False


def send(app_id: int, open_context, folder: Path, minutes: float, help_minutes: float = 30, sign_in: bool = True) -> dict:
    """Fill, ask, submit. Returns {"result", "detail"}; result is applied | submitted-unverified | parked | closed | not-sent | error.
    open_context() gives a browser context manager-free: it is closed here."""
    approval = Approval(app_id, folder, minutes, help_minutes, sign_in)
    set_picked()
    approval.state("filling")
    found = next(iter(parked(app_id)), None)
    job = next(iter(parked_jobs(found["job_url"])), None) if found and found["status"] == "parked" else None
    if job is None:
        return dict(result="not-sent", detail="it isn't on the parked list any more")
    link, ats, reason = target_for(job)
    if reason:
        return dict(result="not-sent", detail=reason)
    if CHECK_STILL_OPEN and check_open(link) == "closed":
        record_application(job["job_url"], "closed", apply_url=link, ats=ats)
        return dict(result="closed", detail="the posting is no longer open")
    ui.job_head(job["title"], job["company"], link)
    started, context = time.time(), open_context()
    try:
        def filled(report) -> None:
            print_report(report)
            approval.page_filled(approval.page)
        tabs = SimpleNamespace(new_page=lambda: approval.new_page(context))
        set_helper(approval.help, approval.questions)
        try:
            status = apply_to_job(tabs, job, link, ats, ask=lambda prompt="": "", show_report=filled, approve=approval)
        except SentByYou:
            status = "applied"
        except Blocked as blocked:
            if approval.by_hand:
                blocked.reason, blocked.detail = BY_HAND, f"you said so ({blocked.reason})"
            record_parked(job["job_url"], blocked.reason, blocked.detail, apply_url=link, ats=ats, questions=blocked.questions)
            return dict(result="parked", detail=str(blocked), later=approval.later, skip=approval.skip)
        except Exception as e:
            now = next(iter(parked(app_id)))["status"]
            run_log.log("ERROR", "remote send failed", job=job["job_url"], status=now, message=str(e)[:300])
            if now != "parked":   # it broke after the click: never offer it again by itself
                return dict(result="error", detail=f"it stopped after Submit was pressed ({type(e).__name__}). Check your email or the employer's site before applying again")
            record_parked(job["job_url"], FILL_ERROR, " ".join(str(e).split())[:120], apply_url=link, ats=ats)
            return dict(result="parked", detail=f"{FILL_ERROR}: {type(e).__name__}")
    finally:
        set_helper(None)
        set_picked()
        try:
            context.close()
        except Exception as e:   # the window was closed, or Ctrl-C ended the browser too
            run_log.log("BROWSER", "already closed", error=type(e).__name__)
    if approval.by_hand and status not in ("applied", "submitted-unverified"):
        record_parked(job["job_url"], BY_HAND, "you said so before it was submitted", apply_url=link, ats=ats)
        return dict(result="parked", detail="you send it yourself")
    if status not in ("applied", "submitted-unverified"):
        return dict(result="not-sent", detail=approval.why_not, declined=approval.declined)
    record_application(job["job_url"], status, apply_url=link, ats=ats, note="approved from Discord")
    daily_limits.record_apply(active_profile_name(), ats)
    if status == "applied":
        try:
            tracking.log_applied(job["job_url"], ats=ats, folder=job_folder(job).name)
        except Exception as e:   # tracking must never break applying
            run_log.log("ERROR", "tracking not started", message=str(e))
    after = sorted(p for p in job_folder(job).glob("submit_*.png") if p.stat().st_mtime >= started - 2)
    return dict(result=status, detail="" if status == "applied" else "Submit was clicked, but the page didn't confirm it: check it by hand",
                after=str(after[-1]) if after else None)


def main() -> None:
    parser = argparse.ArgumentParser(description="Fill one parked job and submit it if it is approved in Discord (started by tools.discord_bot).")
    parser.add_argument("app_id", type=int)
    parser.add_argument("--profile")
    args = parser.parse_args()
    select_profile(args.profile)
    run_log.start("remote send", profile=active_profile_name())
    try:
        run_lock.acquire(run_lock.FULL_AUTO, f"remote send {args.app_id}")   # alone: it needs the browser profile
    except run_lock.Held as held:
        print(f"Not starting: {held}")
        raise SystemExit(EXIT_LOCKED) from None
    folder = folder_for(args.app_id)
    shutil.rmtree(folder, ignore_errors=True)   # only this job's last try: pictures of your answers shouldn't pile up
    folder.mkdir(parents=True, exist_ok=True)
    init_db()
    set_full_auto(True)    # ask nothing in the terminal; what needs you parks the job
    set_approving(True)    # drafts and doubts don't park it: you see them before you approve
    from playwright.sync_api import sync_playwright
    result = dict(result="error", detail="it stopped early")
    try:
        with sync_playwright() as p:
            result = send(args.app_id, lambda: open_profile(p), folder, float(getattr(_cfg, "REMOTE_APPROVAL_MINUTES", 15)),
                          float(getattr(_cfg, "REMOTE_HELP_MINUTES", 30)), sign_in=False)   # it turns out to need a sign-in: set it aside, and you get the link (remote/sign_in_desk.py)
    except KeyboardInterrupt:
        sent = next((j["status"] for j in parked(args.app_id)), "parked") == "submitting"
        result = dict(result="error" if sent else "stopped", detail="you stopped it after Submit was pressed. Check your email before applying again" if sent else "")
        ui.tag("DISCORD", "Stopped.", "warn")
    except Exception as e:
        result = dict(result="error", detail=f"{type(e).__name__}: {' '.join(str(e).split())[:200]}")
        raise
    finally:
        settings.write("state.json", {"token": "", "state": "done", **result}, folder)
        run_log.log("REMOTE", "done", application=args.app_id, result=result["result"], detail=result["detail"])
        ui.tag("DISCORD", f"Result: {result['result']}" + (f" ({result['detail']})" if result["detail"] else ""))
    if result["result"] == "stopped":
        raise SystemExit(EXIT_STOPPED)
    auto_sync()


if __name__ == "__main__":
    main()
