"""Checks the Discord bot without Discord: made-up jobs, a temporary database and a stand-in channel. Run it:  python -m tests.discord_bot

Nothing is sent, the token is not read and no program is started.
"""

import asyncio
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import discord

import remote.discord_app as app
from db import remote as db_remote
from db.engine import get_engine, session_scope
from db.models import Application, Job, Tracking
from db.writes import init_db, record_application, record_parked
from docx import Document
from remote import inbox, program, sign_in_desk
from remote.documents import words as text_of
from remote.messages import button_id
from remote.sign_in_desk import answers_file
from applying import question_pictures

OWNER, CHANNEL = 11, 22
QUESTIONS = [{"label": "Favourite colour", "kind": "select", "options": ["Red", "Blue"]},
             {"label": "Parking space number", "kind": "text", "options": []},
             {"label": "Why do you want this job?", "kind": "textarea", "options": [], "draft": "Because **I** like it. @everyone"},
             {"label": "I am a licensed pilot", "kind": "checkbox", "why": "required checkbox, left for you"},
             {"label": "Country", "kind": "combobox", "options": [f"Country {n}" for n in range(12)]},
             {"label": "Start date year", "kind": "text", "options": []},
             {"label": "Resume", "kind": "note", "why": "needs a file upload"},
             {"label": "Twice", "kind": "text", "options": []}, {"label": "Twice", "kind": "text", "options": []}]


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


need, asked = dict(documents=[], answers=[], history="", problem=""), []   # what a sign-in job gets, and who asked for it


async def what_you_need(job, make=False) -> dict:
    asked.append((job["id"], make))
    return dict(need)


class Channel:
    """Keeps what was posted, after making the library turn it into what it would really send."""

    def __init__(self):
        self.messages, self.edits = [], []   # (text, embed, button ids, file names, pings)

    async def send(self, content=None, embed=None, view=None, files=(), allowed_mentions=None):
        assert len(content or "") <= 2000 and len((embed and embed.description) or "") <= 4096
        if view:
            view.to_components()
        self.messages.append(SimpleNamespace(text=content or "", embed=embed, buttons=ids(view), files=[f.filename for f in files],
                                             pings=(allowed_mentions.to_dict().get("users") if allowed_mentions else None)))

        async def edit(**more):
            pass
        return SimpleNamespace(id=len(self.messages), edit=edit)

    def get_partial_message(self, number):
        async def edit(content=None, embed=None, view=None, attachments=None):
            self.edits.append((number, content))
        return SimpleNamespace(edit=edit)

    @property
    def last(self):
        return self.messages[-1]


def ids(view) -> dict:
    """label -> custom id of everything you can tap"""
    return {getattr(c, "label", None) or getattr(c, "placeholder", None): getattr(c, "custom_id", None) for c in view.children} if view else {}


class Click:
    """A tap, a filled pop-up or a command, and what the bot replied."""

    def __init__(self, custom_id="", user=OWNER, channel=CHANNEL, values=None):
        self.type, self.data = discord.InteractionType.component, {"custom_id": custom_id, "values": values or []}
        self.user, self.channel_id, self.reply, self.message = SimpleNamespace(id=user), channel, {}, SimpleNamespace(id=1)

        def keep(how):
            async def answer(content=None, **more):
                assert not self.reply, "answered twice"
                self.reply = {"how": how, "content": content, **more}
                if more.get("view"):
                    more["view"].to_components()
                if more.get("embed"):
                    assert len(more["embed"].description or "") <= 4096
            return answer

        async def modal(form):
            form.to_dict()
            self.reply = {"how": "modal", "form": form}
        async def later(content=None, **more):
            self.reply = {}
            await keep("later")(content, **more)
        self.edit_original_response = later
        self.response = SimpleNamespace(send_message=keep("send"), edit_message=keep("edit"), defer=keep("defer"), send_modal=modal)

    def text(self) -> str:
        return (self.reply.get("content") or "") + (self.reply["embed"].description or "" if self.reply.get("embed") else "")

    def buttons(self) -> dict:
        return ids(self.reply.get("view"))


async def until(ready, what="it never happened"):
    for _ in range(1000):
        if ready():
            return
        await asyncio.sleep(0.01)
    raise AssertionError(what)


async def checks(folder: Path, db: str, learned: Path) -> None:
    bot = app.Bot(OWNER, CHANNEL, folder=folder)
    bot.channel = channel = Channel()
    by_url = lambda n: next(j for j in (db_remote.parked(i)[0] for i in range(1, 7)) if j["job_url"] == f"https://x.test/{n}")
    job_id = by_url(1)["id"]
    given = lambda: db_remote.parked(job_id)[0]["given"]
    ident = lambda action, n=0, choice=None: button_id(action, db_remote.parked(job_id)[0], n, choice)

    async def click(custom_id, **more) -> Click:
        c = Click(custom_id, **more)
        await bot.on_interaction(c)
        return c

    # ---- one job at a time, with its question
    program.what_you_need = what_you_need
    runs = []
    program.runs = lambda: runs
    await bot.refresh()
    shown = channel.last
    check("it asks about one job only, the one with questions, and pings you", (len(channel.messages), "Favourite colour" in shown.embed.description, shown.pings),
          (1, True, [OWNER]))
    check("its choices are right there", [b for b in shown.buttons if b in ("Red", "Blue", "Later", "Skip this job", "Open the posting")], ["Red", "Blue", "Later", "Skip this job", "Open the posting"])
    check("text from a job page can't format or ping", ("@everyone" in shown.embed.description, "\\*\\*Acme" in shown.embed.description), (False, True))
    record_parked("https://x.test/3", "sign-in needed", "jobs.example.test", db_path=db)
    record_parked("https://x.test/4", "held by a filter", "score", db_path=db)
    await bot.refresh()
    check("other jobs wait their turn", len(channel.messages), 1)

    for who, where in ((99, CHANNEL), (OWNER, 33)):
        c = await click(ident("pick", 0, 1), user=who, channel=where)
        check(f"user {who} in channel {where} is turned away", ("only works for its owner" in c.text(), given()), (True, {}))
    started = []
    program.start = lambda *a: started.append(a) or SimpleNamespace(poll=lambda: 0, returncode=0, stop=lambda: stops.append(2))
    for what in (bot.list_parked, bot.stop_program, bot.show_status, bot.show_next, lambda i: bot.start_program(i, "software", None, True)):
        c = Click(user=99)
        await what(c)
        assert "only works for its owner" in c.text()
    check("a stranger can't use any command", started, [])

    # ---- answering
    c = await click(ident("pick", 0, 1))
    check("a picked choice is saved, and the next question takes its place", (given(), "Parking space" in c.text(), c.reply["how"]), ({"favourite colour": "Blue"}, True, "edit"))
    c = await click(ident("type", 1))
    check("a typed question can be drafted, a picked one can't", ("Draft it for me" in (await click(ident("change"), values=["1"])).buttons(), "Draft it for me" in (await click(ident("change"), values=["0"])).buttons()), (True, False))
    wanted, texts = [], [{"text": "Space 12, next to the door.", "why": ""}, {"text": None, "why": "nothing fits"}, {"text": "Another one.", "why": ""}]

    async def draft(job, ask):
        wanted.append(ask)
        busy = Click()
        await bot.write_draft(busy, job_id, inbox.version(job), 1, "")
        assert "still writing" in busy.text()
        return texts.pop(0)
    program.draft = draft

    async def drafts(note) -> Click:
        pop_up = (await click(ident("note", 1))).reply["form"]
        pop_up.box._value = note
        tap = Click()
        await pop_up.on_submit(tap)
        return tap
    tap = await drafts("by the door")
    check("a draft is shown with your choices, and nothing is saved", ("Space 12" in tap.text(), [b for b in ("Use it", "Edit", "Try again") if b in tap.buttons()], "parking space number" in given()), (True, ["Use it", "Edit", "Try again"], False))
    check("Edit opens it with the draft in it", (await click(ident("type", 1))).reply["form"].box.default, "Space 12, next to the door.")
    tap = await drafts("by the door")
    check("no new draft: it says why and keeps the old one", ("nothing fits" in tap.text(), "Space 12" in tap.text()), (True, True))
    check("your note is still there next time", (await click(ident("note", 1))).reply["form"].box.default, "by the door")
    tap = await drafts("")
    check("Try again tells the model what you didn't want", (wanted[0], wanted[2]["before"], "Another one" in tap.text()),
          ({"question": "Parking space number", "long": False, "note": "by the door", "before": ""}, "Space 12, next to the door.", True))
    check("drafts survive a restart of the bot", app.Bot(OWNER, CHANNEL, folder=folder).questions(db_remote.parked(job_id)[0])[1]["draft"], "Another one.")
    stranger = Click(user=99)
    pop_up = app.DraftNote(bot, db_remote.parked(job_id)[0], inbox.questions(db_remote.parked(job_id)[0])[1], 1)
    pop_up.box._value = ""
    await pop_up.on_submit(stranger)
    check("a stranger can't draft", ("only works for its owner" in stranger.text(), len(wanted)), (True, 3))
    bot.drafts.clear()
    form = c.reply["form"]
    form.box._value = "12"
    reply = Click()
    await form.on_submit(reply)
    check("a typed answer is saved, and the draft shows", (given()["parking space number"], [b for b in ("Use it", "Edit", "Try again") if b in reply.buttons()]), ("12", ["Use it", "Edit", "Try again"]))
    await click(ident("draft", 2))
    check("the draft can be used as it is", given()["why do you want this job"], "Because **I** like it. @everyone")
    await click(ident("pick", 3, 0))
    c = await click(ident("fill"))
    check("nothing is filled while a question is open", ("Country" in c.text(), bot.filling), (True, None))
    c = await click(ident("menu", 4), values=["7"])
    check("a box and a long list", (given()["i am a licensed pilot"], given()["country"]), ("Yes", "Country 7"))
    job = db_remote.parked(job_id)[0]
    items = inbox.questions(job, learned)
    check("a wrong choice is not saved", (inbox.save_answer(job, items[0], "Green", learned, db), given()["favourite colour"]), (None, "Blue"))
    check("a file and a question asked twice are for the computer", [i["here"] for i in items[6:]], [False, False, False])

    # ---- filling: a stand-in for remote/send_one.py goes through `steps`, waiting for your tap at each one
    here = lambda app_id: folder / "remote" / str(app_id)
    doc = Document()
    doc.add_paragraph("Jane Doe")
    doc.add_paragraph("Fixed things", style="List Bullet")
    doc.add_table(1, 2).rows[0].cells[1].text = "2024"
    doc.save(str(folder / "Jane_Resume.docx"))
    check("the text of a resume", text_of(folder / "Jane_Resume.docx"), "Jane Doe\n• Fixed things\n | 2024")
    check("a file that can't be read is only sent", text_of(folder / "jobs.sqlite"), "")
    app.folder_for, app.BUSY_SECONDS, replies, plans = here, 0.01, [], []

    class Filler:
        returncode = None

        def __init__(self, app_id, steps):
            self.folder, self.steps, self.number = here(app_id), steps, 0

        async def wait(self):
            for token, state, _last in self.steps:
                app.settings.write("state.json", {"token": token, "shots": [], "until": 1e10, "doubts": [["Why?", "drafted"]], "sent": False, "reason": "sign-in needed", "detail": "x", "buttons": [{"n": 1, "text": "Save", "enabled": True}, {"n": 2, "text": "Send", "enabled": True}, {"n": 3, "text": "Grey", "enabled": False}],
                                   **({"sent": True, "reason": "the site rejected the submission"} if state == "rejected" else {}), "answers": [{"page": 1, "label": f"Q{n}", "value": "**x** " * 99, "source": "draft"} for n in range(60)], "state": "help" if state == "rejected" else state, "documents": [str(folder / "Jane_Resume.docx"), str(folder / "gone.docx")]}, self.folder)
                while app.settings.read("reply.json", self.folder).get("token") != token:
                    await asyncio.sleep(0.01)
                replies.append(app.settings.read("reply.json", self.folder)["say"])
            result = self.steps[-1][2](replies[-1])
            app.settings.write("state.json", {"token": "", "state": "done", **result}, self.folder)
            self.returncode = 0

    stops = []

    def start_fill(job):
        process = Filler(job["id"], plans.pop(0))
        process.task = asyncio.create_task(process.wait())   # kept, so it isn't thrown away half-way
        process.poll = lambda: process.returncode

        def stop():
            stops.append(1)
            process.task.cancel()
            process.returncode = 3
        process.stop = stop
        return process
    app.FORM_SECONDS = 0.02
    app.run_lock.holders = lambda: runs
    program.fill = start_fill

    def finish(say):
        if say == "yes":
            record_application("https://x.test/1", "applied", db_path=db)
            return {"result": "applied", "detail": ""}
        return {"result": "not-sent", "detail": "you didn't approve it", "declined": True}
    plans += [[("aaaa", "help", None), ("eeee", "choose", None), ("bbbb", "waiting", finish)], [("dddd", "waiting", finish)], [("cccc", "waiting", finish)]]
    runs.append({"command": "apply.py --full-auto"})
    form = app.TypeAnswer(bot, job, items[5], 5)
    form.box._value = "2025"
    reply = Click()
    await form.on_submit(reply)
    check("after the last answer nothing starts: you get the Fill button", (bot.filling, "Fill it and show me" in reply.buttons()), (None, True))
    c = await click(ident("fill"))
    check("it fills when you say so, with a Stop button", ("Filling the form now" in c.text(), bot.filling, "Stop" in c.buttons()), (True, job_id, True))
    check("only plain questions are remembered for other jobs", sorted(json.loads(learned.read_text(encoding="utf-8"))), ["country", "favourite colour", "parking space number"])
    await until(lambda: "busy" in (channel.last.embed.title if channel.last.embed else ""))
    check("a run has the browser: it says so and offers to stop it", "Stop the run and do this now" in channel.last.buttons, True)
    words = []
    program.control_file = SimpleNamespace(write=lambda word, who: words.append(word), STOP="stop", RUN="run", read=lambda: "run")
    await click(channel.last.buttons["Stop the run and do this now"])
    check("and stops it on your word", words, ["stop"])
    runs.clear()
    await until(lambda: "Done, go on" in channel.last.buttons)
    check("a page that needs you: it waits and says what to do", ("Sign in there" in channel.last.embed.description, channel.last.pings), (True, [OWNER]))
    c = await click(f"hanap:yes:{job_id}:aaaa:0")
    check("approving isn't possible there", ("isn't waiting" in c.text(), replies), (True, []))
    c = await click(channel.last.buttons["Done, go on"], user=99)
    check("a stranger can't answer for you", replies, [])
    count = len(channel.messages)
    await bot.refresh()
    check("no other job comes in between", len(channel.messages), count)
    await click(channel.last.buttons["Done, go on"])
    await until(lambda: "2. Send" in channel.last.buttons)
    check("no clear Submit button: it lists them, the greyed out one without a button", ("1. Save" in channel.last.buttons, "3. Grey" in channel.last.buttons, "Grey" in channel.last.embed.description), (True, False, True))
    c = await click(f"hanap:press:{job_id}:eeee:3")
    check("and that one can't be picked", ("isn't waiting" in c.text(), replies), (True, ["go"]))
    c = await click(channel.last.buttons["2. Send"], user=99)
    check("nor by a stranger", replies, ["go"])
    c = await click(channel.last.buttons["2. Send"])
    await until(lambda: "Approve and submit" in channel.last.buttons)
    check("then it shows the form, with every answer in a file", (replies, channel.last.files), (["go", "2"], ["answers.txt"]))
    check("and above it the resume, as the file and as text, without a ping", (channel.messages[-2].files, channel.messages[-2].pings), (["Jane_Resume.docx", "Jane_Resume.txt"], None))
    replies.pop()
    c = await click(f"hanap:yes:{job_id}:zzzz:0")
    check("another form's button approves nothing", ("isn't waiting" in c.text(), replies), (True, ["go"]))
    await click(channel.last.buttons["Don't submit"])
    await until(lambda: bot.filling is None and "Fill it and show me" in channel.last.buttons)
    check("not approved: the same job comes back, and you can change an answer", (replies[-1], "Change an answer" in channel.last.buttons, "Not submitted" in channel.messages[-2].text), ("no", True, True))
    c = await click(f"hanap:yes:{job_id}:bbbb:0")
    check("approving afterwards is too late", "isn't waiting" in c.text(), True)
    c = await click(channel.last.buttons["Change an answer"], values=["0"])
    check("changing an answer shows that question", ("Your answer now: Blue" in c.text(), "Red" in c.buttons()), (True, True))
    c = await click(ident("pick", 0, 0))
    check("the changed answer is saved, and still nothing starts", (given()["favourite colour"], bot.filling), ("Red", None))
    c = await click(ident("fill"))
    stop_button = c.buttons()["Stop"]
    await until(lambda: "Approve and submit" in channel.last.buttons)
    c = Click()
    await bot.start_program(c, "software", None, True)
    check("/start while a form is open says so, with a button", ("a form is open" in c.text(), "Stop the form" in c.buttons(), started), (True, True, []))
    c = await click(stop_button, user=99)
    check("a stranger can't stop it", stops, [])
    await click(stop_button)
    await until(lambda: bot.filling is None and "Open it and fix it with me" in channel.last.buttons)
    check("Stop ends the form, and the job is set aside", (stops, any("Stopped" in m.text for m in channel.messages), str(job_id) in bot.later), ([1], True, True))
    c = await click(ident("fill"))
    await until(lambda: "Approve and submit" in channel.last.buttons)
    approve = channel.last.buttons["Approve and submit"]
    await click(approve)
    again = await click(approve)
    await until(lambda: bot.filling is None and "Open it and fix it with me" in channel.last.buttons)
    check("Approve counts once", (replies[-1], "isn't waiting" in again.text(), any("Submitted" in m.text for m in channel.messages)), ("yes", True, True))

    # ---- jobs that are stuck
    check("the next job is stuck: it offers to fix it with you, and the one that needs a sign-in waits", (bot.current["id"], db_remote.parked(job_id)[0]["status"]), (by_url(2)["id"], "applied"))
    first = bot.current["id"]
    posts = len(channel.messages)
    await click(channel.last.buttons["Later"])
    await until(lambda: len(channel.messages) > posts)
    second = bot.current["id"]
    check("Later brings the next one: the sign-in, last", (second, "needs you to sign in" in channel.last.embed.description, "Open it and fix it with me" in channel.last.buttons), (by_url(3)["id"], True, False))
    again = app.Bot(OWNER, CHANNEL, folder=folder)
    again.channel = channel
    posts = len(channel.messages)
    await again.refresh()
    await again.refresh()
    check("a restart shows the current job again, once", (len(channel.messages), again.current["id"], "moved down" in channel.edits[-1][1]), (posts + 1, second, True))
    bot.current = again.current
    c = await click(channel.last.buttons["Skip this job"])
    check("skipping asks first", (db_remote.parked(second)[0]["status"], "Skip" in c.text()), ("parked", True))
    await click(c.buttons()["Yes, skip it for good"])
    await until(lambda: bot.current is None)
    posts = len(channel.messages)
    check("then it is skipped, and nothing else is asked", (db_remote.parked(second)[0]["status"], len(channel.messages)), ("skipped", posts))
    c = Click()
    await bot.show_next(c)
    await until(lambda: bot.current)
    check("/next brings back what you set to Later", bot.current["id"], first)
    old = channel.last.buttons["Open it and fix it with me"]
    record_parked(by_url(2 if first == by_url(2)["id"] else 3)["job_url"], "unknown required question", "Shoe size", db_path=db, questions=[{"label": "Shoe size", "kind": "text", "options": []}])
    c = await click(old)
    check("a button of an older try does nothing", "out of date" in c.text(), True)
    await bot.refresh()
    check("tried again with a new question: it asks that", "Shoe size" in channel.last.embed.description, True)

    # ---- the program
    c = Click()
    await bot.start_program(c, "software", 3, False)
    check("/start starts it", (started, "Started" in c.text()), ([("software", 3, False)], True))
    check("with the right command", program.arguments("software", 3, False), ["apply.py", "--full-auto", "--profile", "software", "--top", "3", "--cycles", "0"])
    await bot.refresh()
    check("it tells you when the run ended", "it is finished" in channel.last.text, True)
    runs.append({"command": "apply.py --full-auto"})
    c = Click()
    await bot.start_program(c, "software", None, True)
    check("a second run isn't started, and you can stop the first", (len(started), "already running" in c.text(), "Stop the run" in c.buttons()), (1, True, True))
    bot.program = SimpleNamespace(poll=lambda: None, stop=lambda: stops.append(2))
    c = await click(c.buttons()["Stop the run"])
    check("stopping a run offers to stop it at once", ("finishes the job" in c.text(), "Stop right now" in c.buttons()), (True, True))
    await click(c.buttons()["Stop right now"])
    check("and does", stops[-1], 2)
    bot.program = None
    c = Click()
    await bot.stop_program(c)
    check("/stop asks it to stop", (words[-1], "Stopping" in c.text()), ("stop", True))
    runs.clear()
    c = Click()
    await bot.stop_program(c)
    check("/stop with nothing running changes nothing", (len(words), "No run is going" in c.text()), (3, True))
    c = Click()
    await bot.show_status(c)
    check("/status answers", "parked job(s) to go through" in c.text(), True)
    c = Click()
    await bot.list_parked(c)
    check("/parked lists all of them", c.text().splitlines()[0], "2 parked job(s)")
    await open_form(bot, channel, click, db, plans, replies)
    await yourself(bot, channel, click, db)
    await unsettled(bot, channel, click, db, plans, replies)
    await queue(bot, channel, click, folder, db, runs)
    await old_postings(bot, channel, db)
    await bot.close()


async def open_form(bot, channel, click, db: str, plans: list, replies: list) -> None:
    """A page has questions: you answer them while the form stays open, and it goes on from there."""
    with session_scope(db) as s:
        s.add_all([Job(job_url=f"https://x.test/{n}", title=f"Open {n}", company="Acme") for n in (40, 41, 42)])
    ask = [{"label": "Hat size", "kind": "text", "options": []}, {"label": "Shift", "kind": "select", "options": ["Day", "Night"]}]
    for n, tap, said in ((40, "Go on with the form", "go"), (41, "Later", "stop"), (42, "Skip this job", "drop")):
        for job in db_remote.parked():
            app.skip_parked(job["id"])
        url = f"https://x.test/{n}"
        record_parked(url, "application form not found", db_path=db)
        await bot.refresh()
        app_id, starts = bot.current["id"], len(plans)
        plans.append([(f"q{n}", "questions", lambda say: {"result": "parked", "detail": "", "later": say == "stop", "skip": say == "drop"})])
        opened = channel.last.buttons["Open it and fix it with me"]
        record = app.settings.write

        def write(name, state, folder, record=record, url=url):   # like send_one: the questions are in the database before the bot hears of it
            if state.get("state") == "questions":
                record_parked(url, "unknown required question", "Hat size", db_path=db, questions=ask)
            record(name, state, folder)
        app.settings.write = write
        await click(opened)
        await until(lambda: channel.last.embed is not None and "Hat size" in channel.last.embed.description)
        app.settings.write = record
        ident = lambda action, k=0, choice=None: button_id(action, db_remote.parked(app_id)[0], k, choice)
        if n == 40:
            check("a form with questions stays open: they come at once, with a ping", ("form is open in the browser" in channel.last.embed.description, channel.last.pings, bot.filling), (True, [OWNER], app_id))
            box = (await click(ident("type"))).reply["form"]
            box.box._value = "Seven"
            tapped = Click()
            await box.on_submit(tapped)
            check("your answer is saved, and the next question follows", (db_remote.parked(app_id)[0]["given"], "Shift" in tapped.text(), bot.filling), ({"hat size": "Seven"}, True, app_id))
            c = await click(ident("fill"))
            check("it doesn't go on while a question is open", ("Shift" in c.text(), "go" in replies[-1:]), (True, False))
            c = await click(ident("pick", 1, 1))
            check("all answered: one tap goes on, in the same window", ("Go on with the form" in c.buttons(), "Fill it and show me" in c.buttons()), (True, False))
            stranger = await click(c.buttons()[tap], user=99)
            check("a stranger can't", "only works for its owner" in stranger.text(), True)
            button = c.buttons()[tap]
        else:
            button = channel.last.buttons[tap]
            if n == 42:
                button = (await click(button)).buttons()["Yes, skip it for good"]
        await click(button)
        await until(lambda: bot.filling is None)
        check(f"{tap}: the open form hears it, and no second one starts", (replies[-1], len(plans)), (said, starts))
        await bot.refresh()
        check(f"{tap}: and then", (db_remote.parked(app_id)[0]["status"], str(app_id) in bot.later), ("skipped" if said == "drop" else "parked", said == "stop"))
    for job in db_remote.parked():
        app.skip_parked(job["id"])
    bot.later.clear()
    replies.clear()
    await bot.refresh()


async def yourself(bot, channel, click, db: str) -> None:
    """I'll send it myself: the job goes where sign-in jobs go, and you get what you need at once."""
    for job in db_remote.parked():
        app.skip_parked(job["id"])
    with session_scope(db) as s:
        s.add_all([Job(job_url=f"https://x.test/{n}", title=f"Mine {n}", company="Acme") for n in (50, 51)])
    record_parked("https://x.test/50", "application form not found", db_path=db)
    await bot.refresh()
    mine = bot.current["id"]
    c = await click(channel.last.buttons["I'll send it myself"], user=99)
    check("a stranger can't hand it over", db_remote.parked(mine)[0]["reason"], "application form not found")
    c = await click(channel.last.buttons["I'll send it myself"])
    record_parked("https://x.test/51", "unknown required question", "Shoe size", db_path=db, questions=[{"label": "Shoe size", "kind": "text", "options": []}])
    await until(lambda: "You send this one yourself" in (channel.last.embed.description if channel.last.embed else ""))
    check("I'll send it myself: what you need comes at once, never a Fill button", ("yours to send" in c.text(), bot.current["id"], "I applied" in channel.last.buttons, "Open it and fix it with me" in channel.last.buttons),
          (True, mine, True, False))
    await bot.refresh()
    check("and it stays, though another job has a question", bot.current["id"], mine)
    with session_scope(db) as s:
        check("it is marked for good", s.query(Job).filter_by(job_url="https://x.test/50").one().by_hand, True)
    await click(channel.last.buttons["I applied"])
    await until(lambda: bot.current and bot.current["id"] != mine)
    check("you applied: the next job comes", (db_remote.parked(mine)[0]["status"], "Shoe size" in channel.last.embed.description), ("applied", True))
    for job in db_remote.parked():
        app.skip_parked(job["id"])
    await bot.refresh()


async def unsettled(bot, channel, click, db: str, plans: list, replies: list) -> None:
    """A job you tried stays until it is sent, skipped or set to Later. Only then the next one comes."""
    with session_scope(db) as s:
        for n in range(20, 24):
            s.add(Job(job_url=f"https://x.test/{n}", title=f"Tester {n}", company="Acme"))
    for job in db_remote.parked():
        app.skip_parked(job["id"])
    await bot.refresh()
    mine = {}

    async def fill(n, result, status=None, tap=None, step="waiting") -> int:
        """Show job n alone, tap Open it, go through one step, and end with `result`. Another job waits behind it."""
        record_parked(f"https://x.test/{n}", "application form not found", db_path=db)
        await bot.refresh()
        mine[n] = bot.current["id"]
        record_parked("https://x.test/23", "unknown required question", db_path=db, questions=[{"label": "Shoe size", "kind": "text", "options": []}])

        def end(_say):
            if status:
                record_application(f"https://x.test/{n}", status, db_path=db)
            return result
        plans.append([(f"t{n}", step, end)])
        await click(channel.last.buttons["Open it and fix it with me"])
        await until(lambda: ("Fix it and show me again" if tap else "Approve and submit") in channel.last.buttons)
        if tap == "Skip this job":
            c = await click(channel.last.buttons[tap])
            check("skipping from the form asks first", ("Skip this job?" in c.text(), [r for r in replies if r == "drop"]), (True, []))
            await click(c.buttons()["Yes, skip it for good"])
        else:
            await click(channel.last.buttons[tap or "Approve and submit"])
        await until(lambda: bot.filling is None)
        await bot.refresh()
        return mine[n]

    job = await fill(20, {"result": "not-sent", "detail": "no answer within 15 minutes"})
    check("not sent: the same job comes back, not the next", bot.current["id"], job)
    bot.touched = 0
    await bot.refresh()
    again = app.Bot(OWNER, CHANNEL, folder=bot.folder)
    again.channel = channel
    await again.refresh()
    check("and it stays, also after a restart", (bot.current["id"], again.current["id"]), (job, job))
    bot.current = again.current
    await click(channel.last.buttons["Later"])
    await until(lambda: bot.current and bot.current["id"] != job)
    check("Later brings the next one", "Shoe size" in channel.last.embed.description, True)
    app.skip_parked(bot.current["id"])
    await bot.refresh()

    job = await fill(21, {"result": "submitted-unverified", "detail": "x"}, "submitted-unverified")
    check("not confirmed: it asks whether it went through", ("Did it go through?" in channel.last.embed.title, bot.current["id"], channel.last.pings), (True, job, [OWNER]))
    posts, card = len(channel.messages), channel.last
    await bot.refresh()
    again = app.Bot(OWNER, CHANNEL, folder=bot.folder)
    again.channel = channel
    await again.refresh()
    check("once, and no other job comes", len(channel.messages), posts)
    await click(card.buttons["It went through"], user=99)
    check("a stranger can't say so", db_remote.parked(job)[0]["status"], "submitted-unverified")
    await click(card.buttons["It didn't"])
    await until(lambda: bot.current["version"] != app.ASKED)
    check("it didn't: the same job is back", (bot.current["id"], db_remote.parked(job)[0]["status"], "Skip this job" in channel.last.buttons), (job, "parked", True))
    record_application("https://x.test/21", "submitted-unverified", db_path=db)
    bot.current["version"] = ""
    await bot.refresh()
    await click(channel.last.buttons["It went through"])
    await until(lambda: bot.current and bot.current["id"] != job)
    with session_scope(db) as s:
        tracked = [t.stage for t in s.query(Tracking).filter_by(job_url="https://x.test/21")]
    check("it went through: applied, tracked, and the next one comes", (db_remote.parked(job)[0]["status"], tracked, "Shoe size" in channel.last.embed.description), ("applied", ["applied"], True))
    app.skip_parked(bot.current["id"])
    await bot.refresh()

    job = await fill(22, {"result": "parked", "detail": "x", "skip": True}, tap="Skip this job", step="rejected")
    check("rejected: you can fix it, or skip it", ("the site rejected" in next(m for m in reversed(channel.messages) if "Fix it and show me again" in m.buttons).embed.description, replies[-1], db_remote.parked(job)[0]["status"], bot.current["id"] != job),
          (True, "drop", "skipped", True))
    bot.later.clear()


async def queue(bot, channel, click, folder: Path, db: str, runs: list) -> None:
    """Which job comes first, and REMOTE_JOBS: the newest run's jobs or all of them."""
    shoe = [{"label": "Shoe size", "kind": "text", "options": []}]
    began, find = [None], lambda n: next(j for j in db_remote.parked() if j["job_url"] == f"https://x.test/{n}")
    app.last_run.started = lambda: began[0]
    with session_scope(db) as s:
        for n in range(5, 9):
            s.add(Job(job_url=f"https://x.test/{n}", title=f"Tester {n}", company="Acme"))
    for job in db_remote.parked():
        app.skip_parked(job["id"])
    await bot.refresh()
    check("nothing parked: nothing asked", bot.current, None)

    record_parked("https://x.test/5", "application form not found", db_path=db)
    await bot.refresh()
    check("a stuck job is shown when nothing has a question", bot.current["id"], find(5)["id"])
    record_parked("https://x.test/6", "unknown required question", "Shoe size", db_path=db, questions=shoe)
    await bot.refresh()
    check("it stays for a few minutes after you did something", bot.current["id"], find(5)["id"])
    bot.touched = 0
    await bot.refresh()
    check("then a job with a question goes first, and pings you", (bot.current["id"], channel.last.pings, "back in line" in channel.edits[-1][1], str(find(5)["id"]) in bot.later),
          (find(6)["id"], [OWNER], True, False))
    record_parked("https://x.test/7", "unknown required question", "Shoe size", db_path=db, questions=shoe)
    bot.touched = 0
    await bot.refresh()
    check("a job with an open question is never taken away", bot.current["id"], find(6)["id"])

    # jobs that need a sign-in are left out while there are others
    with session_scope(db) as s:
        s.add(Job(job_url="https://x.test/30", title="Members only", company="Acme"))
    before = bot.current
    record_parked("https://x.test/30", "sign-in needed", "jobs.example.test", db_path=db)
    record_parked("https://x.test/30", "error while filling", "window closed", db_path=db)
    members = find(30)["id"]
    check("a job that met a sign-in page is left out, also when the last try ended another way", members in [j["id"] for j in bot.waiting()], False)
    bot.current = {"id": members, "version": "", "message": 1}   # you just tried it
    await bot.refresh()
    check("and it doesn't come back after you tried it: the next job does", (bot.current["id"] != members, "needs you to sign in" in channel.edits[-1][1]), (True, True))
    c = Click()
    await bot.choose_jobs(c, "signin")
    check("/show sign-in jobs: only those", ([j["id"] for j in bot.waiting()], "1 waiting" in c.text()), ([members], True))
    await bot.choose_jobs(Click(), "all")
    check("/show all jobs: left out again", members in [j["id"] for j in bot.waiting()], False)
    # what you get for it: links, documents, answers to copy
    job = db_remote.parked(members)[0]
    letter = folder / "Resume.docx"
    document = Document()
    document.add_paragraph("My resume")
    document.save(str(letter))
    need.update(documents=[str(letter)], answers=[["Zip code", "23510"], ["Social Security Number", "123456789"]], history="Employer: Corner Shop")
    c = await click(button_id("fill", job))
    await until(lambda: "I applied" in channel.last.buttons)
    check("an old Open button doesn't open it: you get what you need", ("sign in" in c.text(), bot.filling, asked[-1]), (True, None, (members, False)))
    check("the documents, the answers and no social security number", (channel.messages[-2].files, channel.last.files, "23510" in channel.last.embed.description, "123456789" in channel.last.embed.description),
          (["Resume.docx", "Resume.txt"], ["answers.txt"], True, False))
    check("there are documents, so none are made", "Make the documents" in channel.last.buttons, False)
    text = answers_file(job, need).fp.read().decode()
    check("answers.txt has the links and the work history", ("Corner Shop" in text, job["link"] in text, "123456789" in text), (True, True, False))
    need.update(documents=[])
    await click(button_id("fill", job))
    await until(lambda: "Make the documents" in channel.last.buttons)
    need.update(documents=[str(letter)])
    card = channel.last
    c = await click(card.buttons["Make the documents"])
    await until(lambda: channel.last.files == ["Resume.docx", "Resume.txt"])
    check("missing documents are made when you ask", ("few minutes" in c.text(), asked[-1]), (True, (members, True)))
    c = await click(card.buttons["I applied"], user=99)
    check("a stranger can't say you applied", (db_remote.parked(members)[0]["status"], "owner" in c.text()), ("parked", True))
    c = await click(card.buttons["I applied"])
    with session_scope(db) as s:
        tracked = s.query(Tracking).join(Job, Job.id == Tracking.job_id).filter(Job.job_url == "https://x.test/30").count()
    check("I applied: recorded and tracked", (db_remote.parked(members)[0]["status"], tracked, "Applied" in c.text()), ("applied", 1, True))
    c = await click(card.buttons["I applied"])
    check("only once", "out of date" in c.text(), True)
    need.update(documents=[], answers=[], history="")
    bot.current = before
    bot.save()

    # a full-auto run starts
    began[0] = datetime.now(app.utcnow().tzinfo) + timedelta(days=1)
    real, late = db_remote.parked, set()
    app.parked = db_remote.parked = lambda app_id=None: [{**j, "updated_at": began[0] + timedelta(minutes=1)} if j["job_url"] in late else j for j in real(app_id)]
    runs.append({"command": "apply.py --full-auto"})
    await bot.refresh()
    check("a run started: an old job stays until the run has one for you", (bot.only_run, bot.current["id"]), (True, find(6)["id"]))
    record_parked("https://x.test/8", "application form not found", db_path=db)
    late.add("https://x.test/8")
    bot.touched = app.time.time()
    await bot.refresh()
    check("and while you are busy with it", bot.current["id"], find(6)["id"])
    bot.touched = 0
    await bot.refresh()
    check("then you only get the run's jobs", (bot.current["id"], [j["id"] for j in bot.waiting()], bot.older()), (find(8)["id"], [find(8)["id"]], 3))
    again = app.Bot(OWNER, CHANNEL, folder=folder)
    check("a restart remembers that", (again.only_run, again.run_seen), (True, bot.run_seen))
    await click(channel.last.buttons["Later"])
    await until(lambda: bot.current is None)
    posts = len(channel.messages)
    await bot.refresh()
    check("not finished while the run goes on", len(channel.messages), posts)
    runs.clear()
    await bot.refresh()
    await bot.refresh()
    check("through with the run: it says so once, and the old ones don't come by themselves", (len(channel.messages), "That's all from this run" in channel.last.text, "3 older" in channel.last.embed.description, bot.current), (posts + 1, True, True, None))
    c = await click(channel.last.buttons["Show older jobs"], user=99)
    check("a stranger can't change it", ("only works for its owner" in c.text(), bot.only_run), (True, True))
    c = Click()
    await bot.show_next(c)
    await until(lambda: bot.current)
    check("/next brings back the run's job first", bot.current["id"], find(8)["id"])
    bot.current = None
    c = await click("hanap:older:0:x:0")
    await until(lambda: bot.current)
    check("Show older jobs shows them all, questions first", (bot.only_run, bot.current["id"], "All parked jobs" in c.text()), (False, find(6)["id"], True))
    await bot.refresh()
    check("and that holds until the next run", bot.only_run, False)
    c = Click()
    await bot.choose_jobs(c, "run")
    check("/show this run", (bot.only_run, "newest run" in c.text()), (True, True))
    c = Click(user=99)
    await bot.choose_jobs(c, "all")
    check("a stranger can't use /show", bot.only_run, True)
    for setting, first, after in (("all", False, False), ("run", True, True), ("auto", False, True)):
        app._cfg.REMOTE_JOBS = setting
        fresh = app.Bot(OWNER, CHANNEL, folder=folder / setting)
        before = fresh.only_run
        fresh.look_for_run()
        check(f"REMOTE_JOBS = {setting}", (before, fresh.only_run), (first, after))
    await asyncio.sleep(0.05)

    # pictures
    question_pictures.FOLDER = folder / "pictures"
    job = find(6)
    items = bot.questions(job)
    check("no picture: the message is as before", bot.card(job, items)["files"], [])
    for name in (f"q_{question_pictures._name('shoe size')}.jpg", "page.jpg"):
        question_pictures.folder_for(job["job_url"]).mkdir(parents=True, exist_ok=True)
        (question_pictures.folder_for(job["job_url"]) / name).write_bytes(b"x")
    card = bot.card(job, items)
    check("the picture of the question is in the message", (card["embed"].image.url, card["files"][0].filename), (f"attachment://q_{question_pictures._name('shoe size')}.jpg", f"q_{question_pictures._name('shoe size')}.jpg"))
    check("a stuck job shows its page", bot.card({**job, "questions": []}, [])["files"][0].filename, "page.jpg")
    notes = {**job, "questions": [{"label": "Photo", "kind": "note", "why": "needs a file upload"}]}
    check("what it can't do is listed with the reason", "Photo: needs a file upload" in bot.card(notes, inbox.questions(notes))["embed"].description, True)
    c = await click(button_id("skipyes", find(6)))
    check("skipping a job throws its pictures away", question_pictures.page_picture(job["job_url"]), None)


async def old_postings(bot, channel, db: str) -> None:
    """A job parked over a week ago is looked up before you are asked about it."""
    for job in db_remote.parked():
        app.skip_parked(job["id"])
    bot.only_run, bot.only_sign_in, bot.current, bot.later = False, False, None, {}
    links = {140: "https://a.test/140", 141: "https://a.test/141", 142: "https://www.indeed.com/viewjob?jk=1", 143: "https://a.test/143", 144: "https://a.test/144"}
    with session_scope(db) as s:
        for n in links:
            s.add(Job(job_url=f"https://x.test/{n}", title=f"Old {n}", company="Acme"))

    def park(n: int, days: int) -> int:
        record_parked(f"https://x.test/{n}", "application form not found", apply_url=links[n], db_path=db)
        app_id = next(j["id"] for j in db_remote.parked() if j["job_url"].endswith(f"/{n}"))
        with session_scope(db) as s:
            s.get(Application, app_id).parked_at = app.utcnow() - timedelta(days=days)
        return app_id
    status = lambda app_id: db_remote.parked(app_id)[0]["status"]
    answers, looked = {links[140]: "closed", links[141]: "closed", links[144]: "closed"}, []
    app.check_open = lambda link: looked.append(link) or answers.get(link, "maybe_closed")
    app._cfg.CHECK_STILL_OPEN = True

    gone, posts = [park(140, 9), park(141, 8)], len(channel.messages)
    await bot.refresh()
    check("only closed ones: marked closed, nothing asked", ([status(i) for i in gone], bot.current), (["closed", "closed"], None))
    check("you are told once, without a ping", (len(channel.messages) - posts, "Old 140" in channel.last.text and "Old 141" in channel.last.text, channel.last.pings), (1, True, None))
    with session_scope(db) as s:
        check("the note doesn't say it was you", "you said" in s.get(Application, gone[0]).note, False)
    looked.clear()
    indeed = park(142, 30)
    await bot.refresh()
    check("an Indeed posting isn't looked up", (bot.current["id"], looked), (indeed, []))
    app.skip_parked(indeed)
    bot.current = None
    unsure = park(143, 30)
    await bot.refresh()
    check("one that may be closed is still yours", (bot.current["id"], status(unsure), looked), (unsure, "parked", [links[143]]))
    bot.current = None
    await bot.refresh()
    check("and isn't looked up again the same day", (bot.current["id"], len(looked)), (unsure, 1))
    app.skip_parked(unsure)
    bot.current = None
    new = park(144, 2)
    await bot.refresh()
    check("a newer job isn't looked up", (bot.current["id"], len(looked)), (new, 1))
    with session_scope(db) as s:
        s.get(Application, new).parked_at = app.utcnow() - timedelta(days=9)
    bot.current, app._cfg.CHECK_STILL_OPEN = None, False
    await bot.refresh()
    check("CHECK_STILL_OPEN = False: nothing is looked up", (bot.current["id"], len(looked)), (new, 1))

    def broken(link):
        raise OSError("no internet")
    bot.current, app._cfg.CHECK_STILL_OPEN, app.check_open = None, True, broken
    await bot.refresh()
    check("the lookup fails: the job is shown", bot.current["id"], new)


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        folder, db, learned = Path(name), str(Path(name) / "jobs.sqlite"), Path(name) / "learned.json"
        init_db(db)
        with session_scope(db) as s:
            for n in range(1, 5):
                s.add(Job(job_url=f"https://x.test/{n}", title=f"Tester {n}", company="**Acme** @everyone"))
        record_parked("https://x.test/1", "unknown required question", "Favourite colour", db_path=db, questions=QUESTIONS)
        record_parked("https://x.test/2", "application form not found", db_path=db)
        real = db_remote.parked, db_remote.skip_parked, inbox.questions, inbox.save_answer, db_remote.settle

        def parked(app_id=None):
            return real[0](app_id, db)
        db_remote.parked = app.parked = parked
        app.skip_parked = lambda app_id: real[1](app_id, db)
        app.settle = lambda app_id, sent, reason: real[4](app_id, sent, reason, db)
        app.record_parked = lambda *a, **k: record_parked(*a, **{**k, "db_path": db})
        finish = db_remote.finish_by_hand
        sign_in_desk.finish_by_hand = lambda app_id, status: finish(app_id, status, db)
        app.finish_by_hand = lambda app_id, status, note: finish(app_id, status, db, note)
        sign_in_desk.daily_limits = SimpleNamespace(record_apply=lambda *args: None)   # not your real count of today
        inbox.questions = lambda job, file=learned: real[2](job, file)
        inbox.save_answer = lambda job, item, text, file=learned, path=db: real[3](job, item, text, file, path)
        app.run_log.log = lambda *args, **more: None
        app.last_run.started = lambda: None
        app._cfg.REMOTE_JOBS = "auto"
        question_pictures.FOLDER = folder / "none"
        asyncio.run(checks(folder, db, learned))
        get_engine(db).dispose()
    print("\nAll Discord bot checks passed.")


if __name__ == "__main__":
    main()
