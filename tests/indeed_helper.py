"""Checks /indeed without Discord or Indeed: made-up jobs, a temporary database and a stand-in channel. Run it:  python -m tests.indeed_helper

Nothing is sent, no browser is opened and the model is never called.
"""

import asyncio
import os
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select

import remote.discord_app as app
import remote.indeed_desk as desk_file
import remote.indeed_jobs as jobs_file
from applying.answers.engine import Answerer
from db import by_hand
from db.engine import get_engine, session_scope
from db.models import Application, Job, Profile, Tracking
from db.writes import init_db, set_apply_url
from remote import program, settings
from runtime.process_info import process_start
from tests.discord_bot import Channel, check, Click, ids, OWNER, CHANNEL, until
from tests.form_filling import RESUME


def card(number: int, **more) -> dict:
    return dict(id=number, profile="tester", title=f"Clerk {number}", company="**Acme** @everyone", location="Lomita, CA", salary="$20 per hour", score=8.0,
                link=f"https://www.indeed.com/viewjob?jk={number}", folder=f"folder{number}", documents=[], answers=[["Desired pay", "$20 per `hour`"]], problem="", **more)


async def desk_checks(folder: Path, db: str) -> None:
    bot = app.Bot(OWNER, CHANNEL, folder=folder)
    bot.channel = channel = Channel()
    bot.soon = lambda: None
    files = folder / "indeed"
    desk = bot.indeed = desk_file.IndeedDesk(bot, files)
    desk.follow = lambda: None   # the checks look themselves
    window = SimpleNamespace(stopped=False, poll=lambda: None)
    window.stop = lambda: setattr(window, "stopped", True)
    started = []
    program.indeed = lambda *args: started.append(args) or window
    program.runs = lambda: []

    def write(ready, state="working", left=0, **more):
        settings.write("state.json", dict(session=desk.session, pid=os.getpid(), process_started=process_start(os.getpid()), state=state, left=left, ready=ready, **more), files)

    def status(number):
        with session_scope(db) as s:
            return s.scalar(select(Application.status).where(Application.job_id == number))

    async def tap(label, buttons=None, **more):
        c = Click((buttons or channel.last.buttons)[label], **more)
        await bot.on_interaction(c)
        return c

    c = Click(user=99)
    await desk.begin(c, "tester", 5)
    check("a stranger can't start it", (desk.on, started), (False, []))
    c = Click()
    await desk.begin(c, "tester", 5)
    check("/indeed starts the program", (desk.on, started[0][:2]), (True, ("tester", 5)))
    await desk.begin(Click(), "tester", 5)
    check("but only once", len(started), 1)
    await desk.look()
    check("nothing is ready yet", channel.messages, [])
    write([card(1), card(2)], left=1)
    await desk.look()
    await desk.look()
    first = channel.last
    check("one job at a time, and it pings you", (len(channel.messages), first.embed.title, bool(first.pings)), (1, "Clerk 1", True))
    check("how many are left", first.embed.footer.text, "2 more after this one")
    check("answers can be copied as they are", "`$20 per 'hour'`" in first.embed.description, True)
    check("a name from the page can't ping", "@everyone" in first.embed.description, False)
    check("missing documents are said", "No documents" in first.embed.description, True)

    c = await tap("I applied", user=99)
    check("a stranger's tap does nothing", (status(1), "only works for its owner" in c.text()), (None, True))
    c = await tap("I applied")
    with session_scope(db) as s:
        tracked = s.execute(select(Tracking.stage, Tracking.profile_id, Tracking.folder)).all()
        mine = s.scalar(select(Profile.id).where(Profile.name == "tester"))
    check("I applied is saved and tracked, for the right profile", (status(1), [tuple(t) for t in tracked]), ("applied", [("applied", mine, "folder1")]))
    check("the program is told", settings.read("taken.json", files)["done"], [1])
    c = await tap("It's closed", first.buttons)
    check("a second tap changes nothing", (status(1), "already recorded" in c.text()), ("applied", True))

    await desk.look()
    check("then the next one", channel.last.embed.title, "Clerk 2")
    await tap("Later")
    check("Later saves nothing", (status(2), desk.done), (None, [1, 2]))
    write([card(n) for n in range(1, 7)])
    await desk.look()
    c = await tap("Skip this job")
    check("Skip asks first", (status(3), c.reply["how"]), (None, "send"))
    await tap("Yes, skip it for good", c.buttons())
    check("then skips, and tidies the job's message", (status(3), channel.edits[-1][1].startswith("Skipped for good")), ("skipped", True))
    await desk.look()
    await tap("It's closed")
    check("closed", status(4), "closed")

    await desk.look()
    form = (await tap("It's on the employer's site")).reply["form"]
    url = lambda: next(j for j in [by_hand.url_of(5)])
    for bad in ("hello", "https://www.indeed.com/x", "javascript:alert(1)", "https://www.linkedin.com/jobs/1"):
        c = Click()
        await desk.save_link(c, 5, "tester", bad)
        check(f"not an employer's link: {bad}", "nothing was saved" in c.text(), True)
    form.box._value = "https://careers.acme.test/jobs/5"
    await form.on_submit(Click())
    with session_scope(db) as s:
        check("the employer's link is saved, and the job stays open", (s.get(Job, 5).apply_url, status(5)), ("https://careers.acme.test/jobs/5", None))

    # ---- a restart of the bot
    await desk.look()
    check("the sixth", channel.last.embed.title, "Clerk 6")
    again = desk_file.IndeedDesk(bot, files)
    check("a restarted bot knows where you were", (again.on, again.shown["id"], again.done), (True, 6, desk.done))
    bot.indeed = desk = again
    desk.follow = lambda: None
    c = Click()
    await bot.show_next(c)
    await desk.look()
    check("/next shows it again", (channel.last.embed.title, channel.edits[-1][1]), ("Clerk 6", "Clerk 6 - \\*\\*Acme\\*\\* @\u200beveryone: moved down"))
    await tap("I applied")
    write([card(n) for n in range(1, 7)], state="done", result="finished", detail="")
    await desk.look()
    check("the end is said once, and parked jobs can come again", ("That's all" in channel.last.text, desk.on), (True, False))

    # ---- stopping, and a program that ends by itself
    await desk.begin(Click(), "tester", 5)
    write([card(7)])
    await desk.look()
    old = channel.last
    c = Click()
    await bot.stop_program(c)
    check("/stop ends it", (desk.on, window.stopped, settings.read("taken.json", files)["stop"]), (False, True, True))
    await tap("I applied", old.buttons)
    check("the last job's buttons still work after it", status(7), "applied")
    await desk.begin(Click(), "tester", 5)
    await desk.look()
    check("the state of the one before isn't used", desk.on, True)
    window.poll = lambda: 1
    await desk.look()
    check("a program that died is said", ("has ended" in channel.last.text, desk.on), (True, False))


def program_checks(folder: Path) -> None:
    job = lambda url, link: dict(job_url=url, apply_url=link)
    for wanted, url, link in ((True, "https://www.indeed.com/viewjob?jk=1", None), (True, "https://www.indeed.com/viewjob?jk=1", "none"),
                              (False, "https://www.indeed.com/viewjob?jk=1", "https://careers.acme.test/1"), (False, "https://www.linkedin.com/jobs/1", None)):
        check(f"by hand: {url} {link}", jobs_file.by_hand_only(job(url, link)), wanted)

    nobody = lambda *a, **k: (_ for _ in ()).throw(AssertionError("you were asked, or the model was"))
    app._cfg.SALARY_IF_NOT_POSTED = 45000   # $21.63 an hour, whatever your profile says
    posting = dict(title="Clerk", company="Acme", description="", salary="$20 - $25 per hour", job_url="https://www.indeed.com/viewjob?jk=1")
    answers = dict(jobs_file.usual_answers(posting, Answerer(RESUME, posting, ask=nobody, learned_file=folder / "none.json", ask_unknown=False, draft_free_text=False, drafter=nobody)))
    check("answers come from the rules", (answers["Desired pay"], answers["Zip code"], answers["Are you at least 18 years old?"]), ("$22 per hour", "23510", "Yes"))
    check("a question without an answer isn't listed", "LinkedIn profile" in answers, False)

    made, synced, result = [], [], []
    jobs_file.LOOK_SECONDS = 0.01
    files = folder / "work"
    make = lambda j: made.append(j["id"]) or dict(id=j["id"])
    t = threading.Thread(target=lambda: result.append(jobs_file.work("s1", [dict(id=n) for n in (1, 2, 3)], files, make, lambda: synced.append(1))), daemon=True)
    t.start()
    t.join(0.5)
    check("only one job ahead", made, [1, 2])
    settings.write("taken.json", dict(session="other", done=[1, 2, 3]), files)
    t.join(0.3)
    check("another session's answers don't count", made, [1, 2])
    settings.write("taken.json", dict(session="s1", done=[1]), files)
    t.join(0.5)
    check("the next when you are done with one", (made, synced), ([1, 2, 3], [1]))
    settings.write("taken.json", dict(session="s1", done=[1, 2, 3]), files)
    t.join(5)
    check("it ends when you are through", result, [True])
    settings.write("taken.json", dict(session="s2", done=[], stop=True), files)
    check("stop", jobs_file.work("s2", [dict(id=1)], files, make), False)


def main() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        folder, db = Path(name), str(Path(name) / "jobs.sqlite")
        init_db(db)
        with session_scope(db) as s:
            s.add(Profile(name="tester"))
            for n in range(1, 9):
                s.add(Job(id=n, job_url=f"https://www.indeed.com/viewjob?jk={n}", title=f"Clerk {n}", company="Acme"))
        real = by_hand.save_by_hand
        desk_file.save_by_hand = lambda *args: real(*args, db_path=db)
        desk_file.is_open = lambda job_id: by_hand.is_open(job_id, db)
        url_of = by_hand.url_of
        by_hand.url_of = desk_file.url_of = lambda job_id: url_of(job_id, db)
        desk_file.set_apply_url = lambda url, link: set_apply_url(url, link, db)
        desk_file.daily_limits.record_apply = lambda *args: None
        app.run_log.log = lambda *args, **more: None
        program_checks(folder)
        asyncio.run(desk_checks(folder, db))
        get_engine(db).dispose()
    print("\nAll Indeed helper checks passed.")


if __name__ == "__main__":
    main()
