"""Checks the Discord bot without Discord: made-up jobs, a temporary database and a stand-in channel. Run it:  python -m tests.discord_bot

Nothing is sent and the token is not read.
"""

import asyncio
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import discord

import remote.discord_app as app
from db import remote as db_remote
from db.engine import get_engine, session_scope
from db.models import Job
from db.writes import init_db, record_application, record_parked
from remote import inbox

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


class Channel:
    """Keeps what was posted, after making the library turn it into what it would really send."""

    def __init__(self):
        self.messages, self.edits, self.texts, self.asked = [], [], [], []

    async def send(self, content=None, embed=None, view=None, files=(), allowed_mentions=None):
        if embed is None or files:
            assert len(content or "") <= 2000
            if embed is None:
                self.texts.append(content)
            else:
                assert len(embed.description) <= 4096
                view.to_components()
                self.asked.append({"files": [f.filename for f in files], "pings": allowed_mentions.to_dict()})

            async def edit(content=None, view=None):
                pass
            return SimpleNamespace(id=0, edit=edit)
        embed.to_dict(), view.to_components()
        self.messages.append((embed, view))
        return SimpleNamespace(id=len(self.messages))

    def get_partial_message(self, number):
        async def edit(content=None, embed=None, view=None):
            self.edits.append((number, content, embed))
        return SimpleNamespace(edit=edit)


class Click:
    """A button press (or a filled pop-up), and what the bot replied."""

    def __init__(self, custom_id="", user=OWNER, channel=CHANNEL, values=None, private=True):
        self.type, self.data = discord.InteractionType.component, {"custom_id": custom_id, "values": values or []}
        self.user, self.channel_id, self.reply = SimpleNamespace(id=user), channel, {}
        self.message = SimpleNamespace(flags=SimpleNamespace(ephemeral=private))

        def keep(how):
            async def answer(content=None, **more):
                self.reply = {"how": how, "content": content, **more}
                if more.get("view"):
                    more["view"].to_components()
                if more.get("embed"):
                    assert len(more["embed"].description or "") <= 4096
            return answer

        async def modal(form):
            form.to_dict()
            self.reply = {"how": "modal", "form": form}
        self.response = SimpleNamespace(send_message=keep("send"), edit_message=keep("edit"), send_modal=modal)

    def text(self) -> str:
        return (self.reply.get("content") or "") + (self.reply["embed"].description or "" if self.reply.get("embed") else "")


async def checks(folder: Path, db: str, learned: Path) -> None:
    bot = app.Bot(OWNER, CHANNEL, folder=folder)
    bot.channel = channel = Channel()
    job_id = db_remote.parked()[0]["id"]
    given = lambda: db_remote.parked(job_id)[0]["given"]
    ident = lambda action, n=0, choice=None: app.button_id(action, db_remote.parked(job_id)[0], n, choice)

    async def click(custom_id, **more) -> Click:
        c = Click(custom_id, **more)
        await bot.on_interaction(c)
        return c

    await bot.refresh()
    check("a job with questions is posted, one without (parked before the bot) is not", len(channel.messages), 1)
    shown = channel.messages[0][0].description
    check("text from a job page can't format or ping", ("@everyone" in shown, "\\*\\*Acme" in shown), (False, True))
    await bot.refresh()
    check("it is posted once", (len(channel.messages), len(channel.edits)), (1, 0))

    for who, where in ((99, CHANNEL), (OWNER, 33)):
        c = await click(ident("pick", 0, 1), user=who, channel=where)
        check(f"user {who} in channel {where} is turned away", ("only works for its owner" in c.text(), given()), (True, {}))
    stranger = Click(user=99)
    await bot.list_parked(stranger)
    check("a stranger can't list the jobs", "only works for its owner" in stranger.text(), True)

    c = await click(ident("show", 0), private=False)
    check("a question opens in a private message", (c.reply["how"], c.reply["ephemeral"], "Favourite colour" in c.text()), ("send", True, True))
    c = await click(ident("pick", 0, 1))
    check("a picked choice is saved, and the next question shows", (given(), "Parking space" in c.text(), c.reply["how"]), ({"favourite colour": "Blue"}, True, "edit"))
    c = await click(ident("type", 1))
    form = c.reply["form"]
    form.box._value = "12"
    reply = Click()
    await form.on_submit(reply)
    check("a typed answer is saved, and the draft shows", (given()["parking space number"], "draft" in reply.text()), ("12", True))
    await click(ident("draft", 2))
    check("the draft can be used as it is", given()["why do you want this job"], "Because **I** like it. @everyone")
    await click(ident("pick", 3, 0))
    await click(ident("menu", 4), values=["7"])
    check("a box and a long list", (given()["i am a licensed pilot"], given()["country"]), ("Yes", "Country 7"))
    job = db_remote.parked(job_id)[0]
    items = inbox.questions(job, learned)
    check("a wrong choice is not saved", (inbox.save_answer(job, items[0], "Green", learned, db), given()["favourite colour"]), (None, "Blue"))
    check("a file and a question asked twice are for the computer", [i["here"] for i in items[6:]], [False, False, False])
    check("and can't be saved", inbox.save_answer(job, items[7], "x", learned, db), None)
    form = app.TypeAnswer(bot, job, items[5], 5)
    form.box._value = "2025"
    reply = Click()
    await form.on_submit(reply)
    check("after the last one it says so", "saved for this job" in reply.text(), True)
    check("only plain questions are remembered for other jobs", sorted(json.loads(learned.read_text(encoding="utf-8"))),
          ["country", "favourite colour", "parking space number"])

    await bot.refresh()
    labels = [b.label for b in app.job_message(db_remote.parked(job_id)[0], inbox.questions(db_remote.parked(job_id)[0]))[1].children]
    check("with every answer in, it offers to fill the form", "Fill it and show me" in labels, True)
    check("the channel message is brought up to date", (len(channel.messages), "Everything you can answer" in channel.edits[-1][2].description), (1, True))
    old = ident("pick", 0, 0)
    again = app.Bot(OWNER, CHANNEL, folder=folder)
    again.channel = channel
    await again.refresh()
    check("a restart doesn't post it again", len(channel.messages), 1)

    record_parked("https://x.test/1", "unknown required question", "Favourite colour", db_path=db, questions=QUESTIONS[:1])
    c = await click(old)
    check("a button of an older try does nothing", ("out of date" in c.text(), given()["favourite colour"]), (True, "Blue"))
    await bot.refresh()
    check("a job parked again gets a new message", len(channel.messages), 2)

    record_parked("https://x.test/3", "sign-in needed", "jobs.example.test", db_path=db)
    record_parked("https://x.test/4", "held by a filter", "score", db_path=db)
    await bot.refresh()
    check("a new job that needs the computer is posted, a filtered one isn't", (len(channel.messages), "sign-in" in channel.messages[-1][0].description), (3, True))
    c = Click()
    await bot.list_parked(c)
    check("/parked lists all of them", c.text().splitlines()[0], "4 parked job(s)")

    # approving: a stand-in for remote/send_one.py waits for the reply, like the real one
    tokens, replies = iter(["aaaa", "bbbb", "cccc"]), []
    here = lambda app_id: folder / "remote" / str(app_id)
    app.folder_for = here

    class Filler:
        returncode = None

        def __init__(self, app_id, code=0):
            self.folder, self.token, self.code, self.rounds = here(app_id), next(tokens) if not code else "", code, 0
            if not code:
                app.settings.write("state.json", {"token": self.token, "state": "waiting", "shots": [], "doubts": [["Why?", "drafted"]], "until": 1e10,
                                   "answers": [{"page": 1, "label": f"Q{n}", "value": "**x** " * 99, "source": "draft"} for n in range(60)]}, self.folder)

        async def wait(self):
            if self.code:
                self.returncode = self.code
                return
            while True:
                await asyncio.sleep(0.01)
                self.rounds += 1
                reply = app.settings.read("reply.json", self.folder)
                if reply.get("token") == self.token:
                    replies.append(reply["approve"])
                    app.settings.write("state.json", {"token": "", "state": "done", "result": "applied" if reply["approve"] else "not-sent", "detail": ""}, self.folder)
                    self.returncode = 0
                    return

    codes = iter([2, 0, 0])   # first apply.py is in the way

    async def start_fill(job):
        return Filler(job["id"], next(codes))
    bot.start_fill, app.LOCKED_WAIT_SECONDS = start_fill, 0

    async def until(ready):
        for _ in range(500):
            if ready():
                return
            await asyncio.sleep(0.01)
        raise AssertionError("it never happened")

    c = Click()
    unanswered = {**db_remote.parked(job_id)[0], "questions": [{"label": "Something new", "kind": "text", "options": []}]}
    await bot.ask_fill(c, unanswered, inbox.questions(unanswered))
    check("nothing is filled while a question is open", ("Answer its questions first" in c.text(), bot.queue), (True, []))
    c = await click(ident("fill"), private=False)
    check("with every question answered, it starts", "Filling it now" in c.text(), True)
    c = await click(ident("fill"), private=False)
    check("a second tap doesn't fill it twice", "already being filled" in c.text(), True)
    await until(lambda: channel.asked)
    check("it waits while apply.py has the browser, and says so once", sum("using the browser" in t for t in channel.texts), 1)
    check("you are asked with the answers in a file", (channel.asked[0]["files"], len(channel.asked)), (["answers.txt"], 1))
    c = await click(f"hanap:yes:{job_id}:aaaa:0", user=99)
    check("a stranger can't approve", ("only works for its owner" in c.text(), replies), (True, []))
    c = await click(f"hanap:yes:{job_id}:zzzz:0")
    check("another form's button approves nothing", ("isn't waiting" in c.text(), replies), (True, []))
    c = await click(f"hanap:no:{job_id}:aaaa:0")
    await until(lambda: bot.worker.done())
    check("Don't submit is passed on", (replies, "Not submitted" in channel.texts[-1]), ([False], True))
    c = await click(f"hanap:yes:{job_id}:aaaa:0")
    check("approving afterwards is too late", ("isn't waiting" in c.text(), replies), (True, [False]))
    await click(ident("fill"), private=False)
    await until(lambda: len(channel.asked) == 2)
    c = await click(f"hanap:yes:{job_id}:bbbb:0")
    again_tap = await click(f"hanap:yes:{job_id}:bbbb:0")
    await until(lambda: bot.worker.done())
    check("Approve is passed on once", (replies, "isn't waiting" in again_tap.text(), "Submitted" in channel.texts[-1]), ([False, True], True, True))

    c = await click(ident("skip"), private=False)
    check("skipping asks first", (db_remote.parked(job_id)[0]["status"], "Skip" in c.text()), ("parked", True))
    await click(ident("skipyes"))
    check("then it is skipped", db_remote.parked(job_id)[0]["status"], "skipped")
    record_application("https://x.test/3", "applied", db_path=db)
    await bot.refresh()
    check("finished jobs lose their buttons", sorted(content.rsplit(": ")[-1] for _n, content, embed in channel.edits[-2:] if embed is None), ["applied", "skipped"])
    await bot.close()


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        folder, db, learned = Path(name), str(Path(name) / "jobs.sqlite"), Path(name) / "learned.json"
        init_db(db)
        with session_scope(db) as s:
            for n in range(1, 5):
                s.add(Job(job_url=f"https://x.test/{n}", title=f"Tester {n}", company="**Acme** @everyone"))
        record_parked("https://x.test/1", "unknown required question", "Favourite colour", db_path=db, questions=QUESTIONS)
        record_parked("https://x.test/2", "sign-in needed", db_path=db)
        real = db_remote.parked, db_remote.skip_parked, inbox.questions, inbox.save_answer
        db_remote.parked = app.parked = lambda app_id=None: real[0](app_id, db)
        app.skip_parked = lambda app_id: real[1](app_id, db)
        inbox.questions = lambda job, file=learned: real[2](job, file)
        inbox.save_answer = lambda job, item, text, file=learned, path=db: real[3](job, item, text, file, path)
        app.run_log.log = lambda *args, **more: None
        asyncio.run(checks(folder, db, learned))
        get_engine(db).dispose()
    print("\nAll Discord bot checks passed.")


if __name__ == "__main__":
    main()
