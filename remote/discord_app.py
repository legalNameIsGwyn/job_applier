"""The Discord side: works through your parked jobs with you, one at a time, and starts or stops apply.py.

It asks a job's questions. Nothing starts by itself: when you tap Fill, it opens remote/send_one.py in a terminal window of its
own, which fills the form. That program waits for you where a page needs
you, and clicks Submit only after your tap on Approve under the pictures of that very form. The bot itself never opens a
browser. Anyone but the owner, or any other channel, is turned away before anything is read.
"""

import asyncio
import io
import os
import time
from datetime import datetime, timedelta

import discord
from discord import app_commands
from discord.ext import tasks

import config.apply_settings as _cfg
from applying import question_pictures
from applying.sign_in import by_hand, needs_sign_in
from applying.park_reasons import BY_HAND, PAGE_CLOSED, SUBMIT_UNCONFIRMED
from config.settings import STALE_AFTER_DAYS
from db.models import utcnow
from db.remote import finish_by_hand, parked, settle, skip_parked, UNSURE
from db.writes import record_parked
from remote import inbox, program, settings
from remote.documents import attachments
from remote.indeed_desk import IndeedDesk
from remote.messages import add_button, approval_message, choose_message, drafting_message, help_message, job_message, name_of, older_view, plain, run_view, stop_view, STYLE, unsure_message
from remote.send_one import folder_for
from remote.sign_in_desk import SignInDesk
from runtime import last_run, run_lock, run_log
from runtime.exit_codes import EXIT_LOCKED, EXIT_NAMES
from still_open.check_url import check_open
from still_open.indeed_policy import is_indeed

STATE = "discord_messages.json"     # the job you are asked about, its message, and the jobs you set to Later
POLL_SECONDS = 10
FORM_SECONDS = 1                    # how often to look what the form being filled needs
BUSY_SECONDS = 3                    # how often to look whether apply.py has let go of the browser
QUIET_MINUTES = 5                   # a job you touched this recently isn't taken away from you
ASKED = "unsure"                    # the version of the current job while you are asked whether it went through
CHECK_AGAIN_HOURS = 24              # how long an old posting that was still there isn't checked again
QUIET_REASONS = {"held by a filter", PAGE_CLOSED}   # nothing for you to fix: only /parked lists them
NEEDED_RIGHTS = ("view_channel", "send_messages", "embed_links", "attach_files", "read_message_history")
OUTCOMES = {"applied": "✅ Submitted", "submitted-unverified": "⚠️ Submitted, not confirmed", "closed": "Closed", "parked": "Still parked", "skipped": "Skipped", "stopped": "⏹️ Stopped",
            "not-sent": "Not submitted", "error": "⚠️ Something went wrong"}
REPLIES = {"yes": ("waiting", "Approved. Submitting..."), "no": ("waiting", "Not submitting it."), "go": ("help", "Going on..."),
           "stop": ("help", "Stopped."), "sent": ("help", "Noted: you submitted it."), "drop": ("help", "Skipped for good."),
           "hand": ("help", "OK, it's yours to send. I close the window and give you the links, documents and answers."),
           "handsend": ("waiting", "OK, not submitted: it's yours to send. I close the window and give you the links, documents and answers."),
           "press": ("choose", "Picked. Next I show you the filled form. Nothing is pressed before you approve it.")}


class TypeAnswer(discord.ui.Modal):
    """The pop-up you type an answer in."""

    def __init__(self, bot: "Bot", job: dict, item: dict, number: int):
        super().__init__(title=f"Question {number + 1}", timeout=3600)
        self.bot, self.app_id, self.version, self.number = bot, job["id"], inbox.version(job), number
        start = item["answer"] if item["answer"] is not None else item.get("draft") or ""
        self.box = discord.ui.TextInput(label=" ".join(item["label"].split())[:45] or "Answer", default=start[:4000] or None, max_length=4000,
                                        style=discord.TextStyle.paragraph if item["kind"] == "textarea" else discord.TextStyle.short)
        self.add_item(self.box)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not self.bot.allowed(interaction):
            return await self.bot.refuse(interaction)
        await self.bot.answer(interaction, self.app_id, self.version, self.number, self.box.value)


class DraftNote(discord.ui.Modal):
    """The pop-up where you can say what a draft should have in it."""

    def __init__(self, bot: "Bot", job: dict, item: dict, number: int):
        super().__init__(title="Draft again" if item.get("draft") else "Draft it for me", timeout=3600)
        self.bot, self.app_id, self.version, self.number = bot, job["id"], inbox.version(job), number
        self.box = discord.ui.TextInput(label="Anything it should say? (you can leave it empty)", default=item.get("note") or None, required=False,
                                        max_length=1000, style=discord.TextStyle.paragraph, placeholder="For example: mention my Excel work")
        self.add_item(self.box)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not self.bot.allowed(interaction):
            return await self.bot.refuse(interaction)
        await self.bot.write_draft(interaction, self.app_id, self.version, self.number, self.box.value.strip())


class Bot(discord.Client):
    def __init__(self, owner: int, channel_id: int, folder=settings.DATA, check_only: bool = False):
        intents = discord.Intents.none()
        intents.guilds = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.owner, self.channel_id, self.folder, self.check_only = owner, channel_id, folder, check_only
        self.problem, self.channel = "", None
        self.filling: int | None = None       # the job whose form is being filled (or waits for the browser)
        self.put_off = False                  # you don't want to wait for the browser after all
        self.worker: asyncio.Task | None = None
        self.form = None                      # its terminal window (remote/window.py)
        self.program = None                   # the window of the run /start began
        self.one_at_a_time = asyncio.Lock()
        self.tree = app_commands.CommandTree(self)
        self.add_commands()
        state = settings.read(STATE, folder)
        self.since = datetime.fromisoformat(state["since"]) if state.get("since") else utcnow()
        self.current: dict | None = state.get("current")       # {"id", "version", "message"}
        self.later: dict = state.get("later") or {}            # job id -> version: not asked again until it changes, or /next
        self.drafts: dict = state.get("drafts") or {}          # job id:version:question -> {"draft", "note"}, until you use one
        self.drafting = False
        self.old_posts: dict = state.get("posted") or {}       # messages of the bot's first version, which posted every job
        self.run_seen: str = state.get("run_seen") or ""       # the start of the run that decided what is shown
        self.setting = getattr(_cfg, "REMOTE_JOBS", "auto")
        self.only_run: bool = state["only_run"] if state.get("setting") == self.setting and "only_run" in state else self.setting == "run"   # True = only the newest run's jobs
        self.told_end: str = state.get("told_end") or ""       # the run whose jobs you have been through
        self.only_sign_in: bool = bool(state.get("only_sign_in"))   # /show sign-in jobs: only those, until you /show something else
        self.checked: dict[int, float] = {}                    # job id -> when its posting was last looked up
        self.touched = 0.0                                     # when you last did something with the current job
        self.just_started = True
        self.by_hand = SignInDesk(self)       # parked jobs that need a sign-in: you apply to those yourself too
        self.indeed = IndeedDesk(self)        # /indeed: jobs you apply to yourself

    def add_commands(self) -> None:
        @self.tree.error
        async def on_error(interaction: discord.Interaction, error: Exception) -> None:
            run_log.log("ERROR", "discord command", error=type(error).__name__, message=str(error)[:300])
            print(f"[DISCORD] A command failed: {type(error).__name__}: {error}", flush=True)
            if not interaction.response.is_done():
                await interaction.response.send_message(f"⚠️ That command failed: {plain(str(error), 300)}", ephemeral=True)

        names = [app_commands.Choice(name=n, value=n) for n in program.profiles()[:25]]

        @self.tree.command(name="start", description="Start applying (apply.py --full-auto) on the computer")
        @app_commands.describe(profile="Which profile to apply with", jobs="Most jobs to open per round", scrape="Also look for new jobs, and keep going until you stop it")
        @app_commands.choices(profile=names)
        async def start(interaction: discord.Interaction, profile: app_commands.Choice[str], jobs: app_commands.Range[int, 1, 100] | None = None, scrape: bool = True) -> None:
            await self.start_program(interaction, profile.value, jobs, scrape)

        @self.tree.command(name="stop", description="Stop the form being filled, or the run after the job it is on")
        async def stop(interaction: discord.Interaction) -> None:
            await self.stop_program(interaction)

        @self.tree.command(name="status", description="What is running, and today's counts")
        async def status(interaction: discord.Interaction) -> None:
            await self.show_status(interaction)

        @self.tree.command(name="next", description="Show the current job again, or bring back the ones you set to Later")
        async def next_job(interaction: discord.Interaction) -> None:
            await self.show_next(interaction)

        @self.tree.command(name="show", description="Which parked jobs to ask about, until the next full-auto run")
        @app_commands.describe(jobs="Only the jobs of the newest run, all of them, or only the ones that need you to sign in")
        @app_commands.choices(jobs=[app_commands.Choice(name="this run", value="run"), app_commands.Choice(name="all jobs", value="all"), app_commands.Choice(name="sign-in jobs and those you send yourself", value="signin")])
        async def show(interaction: discord.Interaction, jobs: app_commands.Choice[str]) -> None:
            await self.choose_jobs(interaction, jobs.value)

        @self.tree.command(name="indeed", description="Go through Indeed's own jobs: you apply, I prepare the documents and keep track")
        @app_commands.describe(profile="Whose jobs", jobs="Most jobs to prepare (10 if you leave it out)")
        @app_commands.choices(profile=names)
        async def indeed(interaction: discord.Interaction, profile: app_commands.Choice[str], jobs: app_commands.Range[int, 1, 50] = 10) -> None:
            await self.indeed.begin(interaction, profile.value, jobs)

        @self.tree.command(name="parked", description="Every parked job, and what it waits for")
        async def parked_command(interaction: discord.Interaction) -> None:
            await self.list_parked(interaction)

    # ---- who may use it
    def allowed(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.owner and interaction.channel_id == self.channel_id

    async def refuse(self, interaction: discord.Interaction) -> None:
        run_log.log("DISCORD", "refused", user=interaction.user.id, channel=interaction.channel_id)
        await interaction.response.send_message("This bot only works for its owner, in its own channel.", ephemeral=True)

    # ---- starting
    async def on_ready(self) -> None:
        if self.watch.is_running():   # a reconnect
            return
        try:
            channel = await self.fetch_channel(self.channel_id)
        except discord.HTTPException as e:
            return await self.give_up(f"it can't open channel {self.channel_id} ({e.text or e.status}). Is the bot in that server, and allowed in the channel?")
        if not isinstance(channel, discord.TextChannel):
            return await self.give_up("that channel isn't a normal text channel.")
        rights = channel.permissions_for(channel.guild.me or await channel.guild.fetch_member(self.user.id))
        missing = [name.replace("_", " ") for name in NEEDED_RIGHTS if not getattr(rights, name)]
        if missing:
            return await self.give_up("in that channel it is not allowed to: " + ", ".join(missing))
        print(f"[DISCORD] Signed in as {self.user}, posting in #{channel.name} ({channel.guild.name}).", flush=True)
        if self.check_only:
            return await self.close()
        print("[DISCORD] Running. Ctrl-C stops it.", flush=True)
        self.channel = channel
        self.save()
        self.tree.copy_global_to(guild=channel.guild)
        await self.tree.sync(guild=channel.guild)
        run_log.log("DISCORD", "started", channel=self.channel_id)
        if not self.watch.is_running():
            self.watch.start()
        self.indeed.follow()   # goes on with /indeed, if it was on when the bot stopped

    async def give_up(self, why: str) -> None:
        self.problem = why
        await self.close()

    def save(self) -> None:
        settings.write(STATE, {"since": self.since.isoformat(), "current": self.current, "later": self.later, "drafts": self.drafts, "posted": self.old_posts,
                               "run_seen": self.run_seen, "only_run": self.only_run, "setting": self.setting, "told_end": self.told_end, "only_sign_in": self.only_sign_in}, self.folder)

    # ---- one job at a time
    @tasks.loop(seconds=POLL_SECONDS)
    async def watch(self) -> None:
        await self.refresh()

    async def refresh(self) -> None:
        """Say when a run ended, and ask about the next job once you are done with the current one."""
        async with self.one_at_a_time:
            try:
                await self.tell_run_ended()
                await self.tidy_old_posts()
                self.look_for_run()
                if self.filling is None and not self.indeed.on:   # one thing at a time: parked jobs wait until /indeed is done
                    await self.ask_next()
                    await self.tell_run_done()
            except Exception as e:   # Discord or the internet is away, or the database is busy: try again next round
                print(f"[DISCORD] This round failed, trying again: {type(e).__name__}: {e}", flush=True)
                run_log.log("ERROR", "discord round", error=type(e).__name__, message=str(e)[:300])

    def soon(self) -> None:
        """Don't make you wait for the next round."""
        self.hurry = asyncio.create_task(self.refresh())

    # ---- which jobs: those of the newest run, or all
    def look_for_run(self) -> None:
        """A --full-auto run started (here or in a terminal): from now on you are asked about its jobs, unless REMOTE_JOBS is "all"."""
        began = last_run.started()
        if began is None or began.isoformat() == self.run_seen:
            return
        self.run_seen, self.only_run = began.isoformat(), self.setting != "all"
        self.save()
        run_log.log("DISCORD", "a new run", started=self.run_seen, only_its_jobs=self.only_run)

    def in_view(self, job: dict) -> bool:
        if self.only_sign_in:
            return needs_sign_in(job)
        return not (self.only_run and self.run_seen) or job["updated_at"] >= datetime.fromisoformat(self.run_seen)

    def to_do(self) -> list[dict]:
        """Every parked job that isn't set to Later, whichever run it is from."""
        return [j for j in parked() if j["reason"] not in QUIET_REASONS and self.later.get(str(j["id"])) != inbox.version(j)]

    def older(self) -> int:
        return sum(not self.in_view(j) and not needs_sign_in(j) for j in self.to_do())

    async def tell_run_done(self) -> None:
        """You are through with the run's jobs: say so once, and offer the older ones. They don't come by themselves."""
        if not self.only_run or not self.run_seen or self.current or self.told_end == self.run_seen or program.runs():
            return
        self.told_end, older = self.run_seen, self.older()
        self.save()
        if older and self.setting != "run":
            await self.ping(content="That's all from this run.", embed=discord.Embed(colour=0x5865F2, description=f"{older} older job(s) are waiting. They stay parked until you want them."), view=older_view())

    async def choose_jobs(self, interaction, which: str, edit: bool = False) -> None:
        if not self.allowed(interaction):
            return await self.refuse(interaction)
        self.look_for_run()
        if which == "signin":
            self.only_sign_in = True
            self.save()
            await interaction.response.send_message(f"Only the jobs that need you to sign in: {len(self.waiting())} waiting for you. `/show all jobs` brings the others back.", ephemeral=True)
            return self.soon()
        self.only_sign_in = False
        if which == "run" and not self.run_seen:
            return await interaction.response.send_message("No full-auto run has been noted yet, so I show all jobs.", ephemeral=True)
        self.only_run = which == "run"
        self.told_end = ""
        self.save()
        count, text = len(self.waiting()), "Only the newest run's jobs" if self.only_run else "All parked jobs"
        text += f": {count} waiting for you. The next full-auto run sets this again."
        if edit:
            await interaction.response.edit_message(content=text, embed=None, view=None)
        else:
            await interaction.response.send_message(text, ephemeral=True)
        self.soon()

    def waiting(self) -> list[dict]:
        """The jobs to ask you about, most useful first: questions, then newly parked ones, then the best score.
        Jobs that need a sign-in are left out until no other job is left, of any run, or you asked for them (/show sign-in jobs)."""
        jobs = self.to_do()
        others = [j for j in jobs if not needs_sign_in(j)]
        if self.only_sign_in or others:
            jobs = [j for j in (jobs if self.only_sign_in else others) if self.in_view(j)]
        return sorted(jobs, key=lambda j: (not inbox.has_open(j), not j["questions"], j["updated_at"] < self.since, -j["score"]))

    async def ask_if_sent(self) -> bool:
        """The job you tried was submitted without a confirmation: the next one waits until you say how it went (or /next)."""
        if self.current["version"] not in ("", ASKED):
            return False
        job = next(iter(parked(self.current["id"])), None)
        if job is None or job["status"] not in UNSURE:
            return False
        if not self.current["version"] and not run_lock.holders():   # once, and not while its form is still open
            embed, view = unsure_message(job)
            message = await self.ping(embed=embed, view=view)
            self.current = {"id": job["id"], "version": ASKED, "message": message.id}
            self.save()
        return True

    async def went_through(self, interaction, app_id: int, sent: bool) -> None:
        if not settle(app_id, sent, SUBMIT_UNCONFIRMED):
            return await interaction.response.send_message("That one is settled already.", ephemeral=True)
        run_log.log("DISCORD", "settled", application=app_id, sent=sent)
        await interaction.response.edit_message(content="✅ Noted: it went through." if sent else "OK, it is parked again.", view=None)
        self.soon()

    async def ask_next(self) -> None:
        if self.current and await self.ask_if_sent():
            return
        jobs, stay, held = self.waiting(), None, False
        if self.current:
            stay = next((j for j in self.to_do() if j["id"] == self.current["id"]), None)
            yours = stay and by_hand(stay) and (self.current.get("held") or self.current["version"] in ("", ASKED))   # you just chose to send it yourself: it stays
            if stay and needs_sign_in(stay) and stay["id"] not in [j["id"] for j in jobs] and not yours:
                await self.edit(self.current["message"], f"{name_of(stay)}: needs you to sign in, so it waits until no other job is left. `/show sign-in jobs` brings it back")
                self.current = stay = None
                self.save()
        if self.current:
            same = stay and inbox.version(stay) == self.current["version"]
            held = bool(stay) and (self.current.get("held") or self.current["version"] in ("", ASKED))   # you tried it: it stays until it is sent, skipped or set to Later
            if same and self.just_started:
                why = "moved down"   # the bot was started again: you may have missed it
            elif same:
                if not self.give_way(stay, jobs):
                    return   # it waits for you
                stay, why = None, "back in line, another job has something to ask"
            else:
                why = "yours to send, see below" if yours else "tried again, see below"
            job = stay or next(iter(parked(self.current["id"])), None)
            why = why if stay or same else "for later" if job and job["status"] == "parked" else job["status"] if job else ""
            await self.edit(self.current["message"], f"{name_of(job)}: {why}" if job else "This job is gone from the database.")
            if stay and same and not held and not (inbox.has_open(stay) and self.in_view(stay)):
                stay = None   # a restart: the first in line, which may be another one
            self.current = None
            self.save()
        self.just_started = False
        job = stay or await self.first_open()
        if job is None or self.filling is not None:   # you can tap Fill on an older message while postings are looked up
            return
        jobs = self.waiting()
        more = len([j for j in jobs if j["id"] != job["id"]])
        message = await self.by_hand.show(job, more) if needs_sign_in(job) else await self.ping(**self.card(job, self.questions(job), waiting=more))
        self.current, self.touched = {"id": job["id"], "version": inbox.version(job), "message": message.id, "held": held}, time.time()
        self.save()
        run_log.log("DISCORD", "asking", job=job["job_url"], questions=len(job["questions"]))

    async def first_open(self) -> dict | None:
        """The first job in line. One parked over STALE_AFTER_DAYS ago is looked up first: when its posting is gone it is marked closed,
        and the next one takes its place. A site that doesn't say so for sure counts as open."""
        closed = []
        while (job := next(iter(self.waiting()), None)) and await self.is_gone(job):
            if self.filling is not None or not finish_by_hand(job["id"], "closed", note="the posting was gone when Discord came to it"):
                break
            question_pictures.forget(job["job_url"])
            run_log.log("DISCORD", "old job closed", job=job["job_url"])
            closed.append(name_of(job))
        if closed:
            names = "\n".join(f"- {name}" for name in closed[:15]) + (f"\n- and {len(closed) - 15} more" if len(closed) > 15 else "")
            await self.channel.send(f"No longer open, so I marked them closed:\n{names}"[:2000])
        return job

    async def is_gone(self, job: dict) -> bool:
        """Never for Indeed: that check opens a browser, which the bot doesn't do."""
        old = job["parked_at"] and job["parked_at"] < utcnow() - timedelta(days=STALE_AFTER_DAYS)
        if not old or not _cfg.CHECK_STILL_OPEN or is_indeed(job["link"]) or time.time() - self.checked.get(job["id"], 0) < CHECK_AGAIN_HOURS * 3600:
            return False
        self.checked[job["id"]] = time.time()
        try:
            return await asyncio.to_thread(check_open, job["link"]) == "closed"
        except Exception as e:   # not knowing is no reason to hold the job back
            run_log.log("ERROR", "old job not checked", job=job["job_url"], error=type(e).__name__)
            return False

    def give_way(self, current: dict, jobs: list[dict]) -> bool:
        """Should the job on screen make room? Never once you tried it, nor while it has a question for you and belongs to what you asked for, nor
        right after you did something with it. Otherwise yes, when a job that does belong has more to ask."""
        if self.current.get("held") or not jobs or jobs[0]["id"] == current["id"] or time.time() - self.touched < QUIET_MINUTES * 60:
            return False
        return not self.in_view(current) or (not inbox.has_open(current) and inbox.has_open(jobs[0]))

    def card(self, job: dict, items: list[dict], number: int | None = None, waiting: int = 0, note: str = "") -> dict:
        """The message about a job, with the picture of the question it shows or of the page it is stuck on."""
        embed, view = job_message(job, items, number, waiting, note, is_open=bool(self.open_token(job["id"])))
        number = inbox.next_open(items) if number is None else number
        if number is not None:
            picture = question_pictures.picture_of(job["job_url"], items[number]["key"])
        elif any(i["here"] for i in items):
            picture = None   # everything is answered
        else:
            picture = next(filter(None, (question_pictures.picture_of(job["job_url"], i["key"]) for i in items if not i["doubt"])), None) or question_pictures.page_picture(job["job_url"])
        if picture:
            embed.set_image(url=f"attachment://{picture.name}")
        return dict(embed=embed, view=view, files=[discord.File(str(picture))] if picture else [])

    @staticmethod
    def replaced(card: dict) -> dict:
        """A card for a message that is already there: its picture takes the place of the old one."""
        return dict(embed=card["embed"], view=card["view"], attachments=card["files"])

    async def ping(self, content: str = "", **what):
        """A message that notifies you."""
        return await self.channel.send(f"<@{self.owner}> {content}".strip(), allowed_mentions=discord.AllowedMentions(users=[discord.Object(self.owner)]), **what)

    async def edit(self, message_id: int, content: str) -> None:
        try:
            await self.channel.get_partial_message(message_id).edit(content=content, embed=None, view=None, attachments=[])
        except discord.NotFound:
            pass   # you deleted the message

    async def tidy_old_posts(self) -> None:
        for key in list(self.old_posts):
            job = next(iter(parked(int(key))), None)
            await self.edit(self.old_posts[key]["message"], f"{name_of(job) if job else 'A job'}: I now ask about one job at a time.")
            del self.old_posts[key]
            self.save()

    # ---- your taps
    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.type is not discord.InteractionType.component:
            return
        parts = str((interaction.data or {}).get("custom_id", "")).split(":")
        if parts[0] == "indeed" and len(parts) == 4:
            return await (self.indeed.tapped(interaction, parts[1], int(parts[2]), parts[3]) if self.allowed(interaction) else self.refuse(interaction))
        if parts[0] != "hanap" or len(parts) < 5:
            return
        if not self.allowed(interaction):
            return await self.refuse(interaction)
        action, app_id, version, number = parts[1], int(parts[2]), parts[3], int(parts[4])
        self.touched = time.time()
        if action == "older":
            return await self.choose_jobs(interaction, "all", edit=True)
        if action == "askdrop":
            view = discord.ui.View(timeout=None)
            add_button(view, "Yes, skip it for good", STYLE.danger, f"hanap:drop:{app_id}:{version}:0")
            return await interaction.response.send_message("Skip this job?", view=view, ephemeral=True)
        if action in ("went", "wentnot"):
            return await self.went_through(interaction, app_id, action == "went")
        if action in REPLIES:
            return await self.reply_to_form(interaction, app_id, version, action, number)
        if action == "stoprun":
            return await interaction.response.edit_message(content=self.stop_run(), view=self.hard_stop())
        if action == "killrun":
            if self.program:
                self.program.stop()
            return await interaction.response.edit_message(content="⏹️ Stopping it right now." if self.program else "It isn't running any more.", view=None)
        if action == "stopfill":
            return await interaction.response.edit_message(content=self.stop_form(), view=None)
        if action == "putoff":
            self.put_off = True
            return await interaction.response.edit_message(content="OK, for later.", view=None)
        job, items = await self.load(interaction, app_id, version, number if action in ("pick", "menu", "draft", "type", "note") else None)
        if job is None:
            return
        token = self.open_token(app_id)
        if self.filling == app_id and not token:
            await interaction.response.send_message("I'm filling that one right now.", ephemeral=True)
        elif token and action in ("fill", "later", "skipyes", "byhand"):   # its form is open and waits for this
            if action == "fill" and inbox.next_open(items) is not None:
                return await self.show(interaction, job, items, None)
            await self.reply_to_form(interaction, app_id, token, {"fill": "go", "later": "stop", "skipyes": "drop", "byhand": "hand"}[action], wanted="questions")
        elif action in ("pick", "menu"):
            choice = int(parts[5] if action == "pick" else interaction.data["values"][0])
            await self.answer(interaction, app_id, version, number, items[number]["choices"][choice])
        elif action == "draft":
            await self.answer(interaction, app_id, version, number, items[number].get("draft") or "")
        elif action == "type":
            await interaction.response.send_modal(TypeAnswer(self, job, items[number], number))
        elif action == "note":
            await interaction.response.send_modal(DraftNote(self, job, items[number], number))
        elif action == "change":
            await self.show(interaction, job, items, int(interaction.data["values"][0]))
        elif action == "byhand":
            await self.send_yourself(interaction, job)
        elif action == "fill" and needs_sign_in(job):   # an older message: this kind is never opened now
            await interaction.response.edit_message(content=f"{name_of(job)} needs you to sign in. What you need is below.", embed=None, view=None, attachments=[])
            await self.by_hand.show(job)
        elif action == "fill":
            await self.fill_now(interaction, job, items)
        elif action in ("handapplied", "handclosed"):
            await self.by_hand.finish(interaction, job, action.removeprefix("hand"))
        elif action == "handdocs":
            await self.by_hand.make(interaction, job)
        elif action == "later":
            self.later[str(app_id)] = version
            self.save()
            await interaction.response.defer()
            self.soon()
        elif action == "skip":
            view = discord.ui.View(timeout=None)
            add_button(view, "Yes, skip it for good", STYLE.danger, f"hanap:skipyes:{app_id}:{version}:0")
            await interaction.response.send_message(f"Skip **{name_of(job)}**?", view=view, ephemeral=True)
        elif action == "skipyes":
            done = skip_parked(app_id)
            if done:
                question_pictures.forget(job["job_url"])
            run_log.log("DISCORD", "skipped", job=job["job_url"], done=done)
            await interaction.response.edit_message(content="Skipped." if done else "It isn't parked any more.", view=None)
            self.soon()

    def open_token(self, app_id: int) -> str:
        """The token of a form that is open in the browser and waits for your answers, or ""."""
        state = settings.read("state.json", folder_for(app_id)) if self.filling == app_id else {}
        waits = state.get("state") == "questions" and settings.read("reply.json", folder_for(app_id)).get("token") != state["token"]
        return state["token"] if waits else ""

    async def send_yourself(self, interaction, job: dict) -> None:
        """You'd rather send this one yourself: it is never opened again, and you get what you need to apply."""
        record_parked(job["job_url"], BY_HAND, "you said so in Discord")
        run_log.log("DISCORD", "you send it yourself", job=job["job_url"])
        self.current = {"id": job["id"], "version": "", "message": interaction.message.id if interaction.message else 0}   # it stays: what you need comes next
        self.save()
        await interaction.response.edit_message(content=f"✋ {name_of(job)}: yours to send. What you need comes below.", embed=None, view=None, attachments=[])
        self.soon()

    # ---- drafting
    def questions(self, job: dict) -> list[dict]:
        """The job's questions, with the drafts you asked for."""
        return [{**item, **self.drafts.get(self.draft_key(job, item), {})} for item in inbox.questions(job)]

    @staticmethod
    def draft_key(job: dict, item: dict) -> str:
        return f"{job['id']}:{inbox.version(job)}:{item['key']}"

    async def write_draft(self, interaction, app_id: int, version: str, number: int, note: str) -> None:
        """Let the model write an answer, then show it under the question. It is saved as your answer only when you use it."""
        job, items = await self.load(interaction, app_id, version, number)
        if job is None:
            return
        if self.drafting or (self.filling == app_id and not self.open_token(app_id)):
            return await interaction.response.send_message("I'm still writing another draft. Try again in a moment." if self.drafting else "I'm filling that one right now.", ephemeral=True)
        self.drafting, item = True, items[number]
        try:
            await interaction.response.edit_message(embed=drafting_message(job, item), view=None, attachments=[])
            about = f" (about: {item['beside']})" if item.get("beside") else ""
            made = await program.draft(job, dict(question=item["label"] + about, long=item["kind"] == "textarea", note=note, before=item.get("draft") or ""))
        except Exception as e:
            run_log.log("ERROR", "discord draft", error=type(e).__name__, message=str(e)[:300])
            made = dict(text=None, why=type(e).__name__)
        finally:
            self.drafting = False
        run_log.log("DISCORD", "drafted", job=job["job_url"], question=item["label"], words=len((made["text"] or "").split()), why=made["why"] or None)
        key = self.draft_key(job, item)
        kept = {**self.drafts.pop(key, {}), "note": note, **({"draft": made["text"]} if made["text"] else {})}
        self.drafts = dict([*self.drafts.items(), (key, kept)][-20:])
        self.save()
        job = next(iter(parked(app_id)), None)
        if job is None or job["status"] != "parked" or inbox.version(job) != version:
            return await interaction.edit_original_response(content="This job was tried again or isn't parked any more.", embed=None, view=None)
        self.touched = time.time()
        await interaction.edit_original_response(**self.replaced(self.card(job, self.questions(job), number, self.after(job),
                                                 "" if made["text"] else f"⚠️ No draft: {plain(made['why'], 300)}. A note with the facts can help.")))

    def after(self, job: dict) -> int:
        return sum(j["id"] != job["id"] for j in self.waiting())

    async def load(self, interaction, app_id: int, version: str, number: int | None):
        """The job a button belongs to, read again from the database. (None, None) = it is out of date, and you were told."""
        job = next(iter(parked(app_id)), None)
        items = self.questions(job) if job else []
        if job is None or job["status"] != "parked" or inbox.version(job) != version or (number is not None and not 0 <= number < len(items)):
            await interaction.response.send_message("That message is out of date: the job was tried again or isn't parked any more.", ephemeral=True)
            return None, None
        return job, items

    async def show(self, interaction, job: dict, items: list[dict], number: int | None, note: str = "") -> None:
        self.touched = time.time()
        await interaction.response.edit_message(**self.replaced(self.card(job, items, number, self.after(job), note)))

    async def answer(self, interaction, app_id: int, version: str, number: int, text: str) -> None:
        job, items = await self.load(interaction, app_id, version, number)
        if job is None:
            return
        if self.filling == app_id and not self.open_token(app_id):
            return await interaction.response.send_message("I'm filling that one right now, so this wasn't saved.", ephemeral=True)
        if inbox.save_answer(job, items[number], text) is None:
            return await self.show(interaction, job, items, number, "⚠️ That isn't one of the choices, so nothing was saved.")
        run_log.log("DISCORD", "answered", job=job["job_url"], question=items[number]["label"])
        job = next(iter(parked(app_id)))
        items = self.questions(job)
        following = inbox.next_open(items, number)
        if following is not None:
            return await self.show(interaction, job, items, following, "✅ Saved.")
        await self.show(interaction, job, items, None, "✅ Saved.")   # everything is answered: you decide when it is filled

    # ---- filling and sending
    async def fill_now(self, interaction, job: dict, items: list[dict]) -> None:
        if inbox.next_open(items) is not None:
            return await self.show(interaction, job, items, None)
        if self.filling is not None:
            return await interaction.response.send_message("I'm still on another form. Finish that one first.", ephemeral=True)
        self.filling, self.put_off = job["id"], False
        self.current = {"id": job["id"], "version": "", "message": interaction.message.id if interaction.message else 0}   # "" = ask again after it
        self.save()
        await interaction.response.edit_message(embed=discord.Embed(title=plain(job["title"], 200), colour=0x5865F2,
                                                description=f"**{plain(job['company'], 100)}**\n\nFilling the form now. You can watch it in the terminal window on your computer. I ask you here when I need you, and show you the form before anything is submitted."), view=stop_view(job["id"]), attachments=[])
        self.worker = asyncio.create_task(self.work(job["id"]))

    async def work(self, app_id: int) -> None:
        try:
            await self.fill(app_id)
        except Exception as e:
            print(f"[DISCORD] Filling failed: {type(e).__name__}: {e}", flush=True)
            run_log.log("ERROR", "discord fill", application=app_id, error=type(e).__name__, message=str(e)[:300])
        finally:
            self.filling = self.form = None
        await self.refresh()

    def stop_form(self) -> str:
        """Stop the form that is being filled, or the wait for the browser."""
        if self.filling is None:
            return "No form is being filled any more."
        self.put_off = True
        run_log.log("DISCORD", "stop form", application=self.filling)
        if self.form:
            self.form.stop()
        return "⏹️ Stopping the form."

    def stop_run(self) -> str:
        stopped = program.stop()
        run_log.log("DISCORD", "stop run", running=stopped)
        return "⏹️ Stopping: it finishes the job it is on first." if stopped else "No run is going."

    def hard_stop(self) -> discord.ui.View | None:
        """Only a run that /start opened can be stopped at once; another one has its own window."""
        return run_view(now=True) if self.program and self.program.poll() is None else None

    def set_aside(self, app_id: int) -> None:
        job = next(iter(parked(app_id)), None)
        if job and job["status"] == "parked":
            self.later[str(app_id)] = inbox.version(job)
            self.save()

    async def browser_free(self, job: dict) -> bool:
        """Wait until no run uses the browser. False = you put the job off instead."""
        message = None
        while run_lock.holders():   # a run, or a form this bot was filling before it was restarted
            if message is None and program.runs():
                view = discord.ui.View(timeout=None)
                add_button(view, "Stop the run and do this now", STYLE.primary, f"hanap:stoprun:{job['id']}:x:0")
                add_button(view, "Later", STYLE.secondary, f"hanap:putoff:{job['id']}:x:0")
                message = await self.ping(view=view, embed=discord.Embed(title="The browser is busy", colour=0xE0A030,
                                          description=f"apply.py is running, so I can't fill **{name_of(job)}** yet. I start as soon as that run ends."))
            if self.put_off:
                return False
            await asyncio.sleep(BUSY_SECONDS)
        if self.put_off:
            return False
        if message is not None:
            await self.edit(message.id, f"The browser is free: filling {name_of(job)}.")
        return True

    async def fill(self, app_id: int) -> None:
        while True:
            job = next(iter(parked(app_id)), None)
            if job is None or job["status"] != "parked":
                return
            if not await self.browser_free(job):
                return self.set_aside(app_id)
            settings.write("state.json", {"token": "", "state": "starting"}, folder_for(app_id))   # forget the try before this one
            self.form, asked, token = program.fill(job), [], ""
            while self.form.poll() is None:
                state = settings.read("state.json", folder_for(app_id))
                if state.get("state") in ("waiting", "help", "choose", "questions") and state["token"] != token:
                    token = state["token"]
                    asked.append(await self.ask_about_form(job, state))
                await asyncio.sleep(FORM_SECONDS)
            if self.form.returncode != EXIT_LOCKED or self.put_off:
                break
            await asyncio.sleep(BUSY_SECONDS)   # a run took the browser just before us: wait for it
        state = settings.read("state.json", folder_for(app_id))
        if state.get("state") != "done":
            state = {"result": "stopped", "detail": ""} if self.put_off else {"result": "error", "detail": "the program that fills the form stopped. If you had approved it, check your email before trying again"}
        if state.get("skip") and skip_parked(app_id):
            question_pictures.forget(job["job_url"])
            state = {"result": "skipped"}
        await self.tell_result(job, state, asked)
        after = next(iter(parked(app_id)), None)
        if after and after["status"] == "parked" and (state.get("later") or (self.put_off and not inbox.has_open(after))):
            self.set_aside(app_id)   # you said Later or Stop. Anything else: the same job comes back, and you decide

    async def tell_result(self, job: dict, state: dict, asked: list) -> None:
        result, detail = state.get("result") or "error", state.get("detail") or ""
        text = f"**{OUTCOMES.get(result, result)}**: {name_of(job)}" + (f" ({plain(detail, 300)})" if detail else "")
        run_log.log("DISCORD", "result", job=job["job_url"], result=result)
        for message in asked:   # their buttons are finished
            try:
                await message.edit(view=None)
            except discord.HTTPException:
                pass
        picture = [discord.File(state["after"])] if state.get("after") and os.path.exists(state["after"]) else []
        await self.channel.send(text, files=picture)

    async def ask_about_form(self, job: dict, state: dict):
        """A page that needs you, its questions, or the filled form to approve."""
        if state["state"] == "questions":
            job = next(iter(parked(job["id"])))   # the questions were saved with it just now
            run_log.log("DISCORD", "asking, the form stays open", job=job["job_url"], questions=len(job["questions"]))
            return await self.ping(**self.card(job, self.questions(job)))
        folder = folder_for(job["id"])
        files = [discord.File(str(folder / name)) for name in state["shots"] if (folder / name).exists()]
        if state["state"] == "help":
            embed, view = help_message(job, state)
        elif state["state"] == "choose":
            embed, view = choose_message(job, state)
        else:
            await self.show_documents(job, state)
            embed, view, full = approval_message(job, state)
            files.append(discord.File(io.BytesIO(full.encode("utf-8")), filename="answers.txt"))
        run_log.log("DISCORD", {"help": "asked for help", "choose": "asked which button"}.get(state["state"], "asked for approval"), job=job["job_url"], pictures=len(state["shots"]))
        return await self.ping(embed=embed, view=view, files=files)

    async def show_documents(self, job: dict, state: dict) -> None:
        """What was attached to the form, above the message you approve: the files, and their text to read right here."""
        try:
            files = attachments(state.get("documents") or [])
            if files:
                await self.channel.send(f"📎 Attached to the form for {name_of(job)}:", files=files)
        except Exception as e:   # you can still approve: the names are in the list of answers
            run_log.log("ERROR", "documents not shown", job=job["job_url"], error=type(e).__name__)

    async def reply_to_form(self, interaction, app_id: int, token: str, say: str, number: int = 0, wanted: str = "") -> None:
        """Your tap under a form. It counts only for the question it was shown for, once."""
        usual, text = REPLIES[say]
        wanted = wanted or usual
        folder = folder_for(app_id)
        state = settings.read("state.json", folder)
        is_there = state.get("state") == wanted or (wanted == "help" and state.get("state") == "choose")
        if say == "press":
            is_there = is_there and any(b["n"] == number and b["enabled"] for b in state["buttons"])
            say = str(number)
        if not is_there or not token or state.get("token") != token or settings.read("reply.json", folder).get("token") == token:
            return await interaction.response.send_message("That form isn't waiting any more. Nothing was done.", ephemeral=True)
        settings.write("reply.json", {"token": token, "say": say}, folder)
        run_log.log("DISCORD", "reply", application=app_id, say=say)
        await interaction.response.edit_message(content=text, view=None)

    # ---- the program
    async def start_program(self, interaction, profile: str, jobs: int | None, scrape: bool) -> None:
        if not self.allowed(interaction):
            return await self.refuse(interaction)
        if self.filling is not None:
            run_log.log("DISCORD", "start refused", why="a form is being filled")
            return await interaction.response.send_message("⚠️ Not started: a form is open, and only one program can use the browser. Stop the form, then type `/start` again.",
                                                           view=stop_view(self.filling, "Stop the form"))
        going = program.runs()
        if going:
            run_log.log("DISCORD", "start refused", why="a run is going")
            return await interaction.response.send_message(f"⚠️ Not started: it is already running ({plain(going[0].get('command', ''), 200)}).", view=run_view())
        self.program = program.start(profile, jobs, scrape)
        what = "It looks for new jobs, applies, and repeats until you stop it." if scrape else "It works through the jobs it already has, then ends."
        await interaction.response.send_message(f"▶️ Started for **{plain(profile, 50)}**" + (f", at most {jobs} job(s) per round" if jobs else "") +
                                                f". {what} Watch it in the terminal window on your computer. Jobs that need you come here.\n{plain(program.policy.describe(), 500)}", view=run_view())

    async def stop_program(self, interaction) -> None:
        if not self.allowed(interaction):
            return await self.refuse(interaction)
        if self.filling is not None:
            return await interaction.response.send_message(self.stop_form())
        if self.indeed.on and not program.runs():
            return await interaction.response.send_message(self.indeed.stop())
        view = self.hard_stop()
        await interaction.response.send_message(self.stop_run(), **({"view": view} if view else {}))

    async def tell_run_ended(self) -> None:
        if self.program is None or self.program.poll() is None:
            return
        code, self.program = self.program.returncode, None
        why = {"ok": "it is finished", "stopped": "you stopped it", "locked": "another run was going"}.get(EXIT_NAMES.get(code, ""), "something went wrong: look at today's log in data/logs")
        await self.channel.send(f"⏹️ The run ended: {why}.")

    async def show_status(self, interaction) -> None:
        if not self.allowed(interaction):
            return await self.refuse(interaction)
        lines = [plain(line, 350) for line in program.status()] + [f"{len(self.waiting())} parked job(s) to go through with you, {len(self.later)} set to Later",
                                                                       f"Asking about: only the jobs of the newest run ({self.older()} older ones wait)" if self.only_run and self.run_seen else "Asking about: all parked jobs"]
        if self.indeed.on:
            lines.append("/indeed is on: parked jobs wait until you are through with it")
        await interaction.response.send_message("\n".join(lines)[:2000], ephemeral=True)

    async def show_next(self, interaction) -> None:
        if not self.allowed(interaction):
            return await self.refuse(interaction)
        if self.filling is not None:
            return await interaction.response.send_message("I'm filling a form for you. The next job comes after it.", ephemeral=True)
        if self.indeed.on:
            return await self.indeed.show_again(interaction)
        if self.current:
            await self.edit(self.current["message"], "Not confirmed: check it by hand." if self.current["version"] == ASKED else "Moved down.")
            self.current = None
        elif not self.waiting():   # bring back the ones you set to Later, of the jobs you are asked about
            self.later = {str(j["id"]): self.later[str(j["id"])] for j in parked() if str(j["id"]) in self.later and not self.in_view(j)}
        self.save()
        if self.waiting():
            await interaction.response.send_message("Here it is:", ephemeral=True)
        elif self.only_run and self.older():
            await interaction.response.send_message(f"No job of the newest run needs you. {self.older()} older one(s) are waiting.", view=older_view())
        else:
            await interaction.response.send_message("No parked job needs you.", ephemeral=True)
        self.soon()

    async def list_parked(self, interaction: discord.Interaction) -> None:
        if not self.allowed(interaction):
            return await self.refuse(interaction)
        jobs = parked()
        lines = [f"{len(jobs)} parked job(s)"]
        for n, job in enumerate(jobs):
            line = f"• {plain(job['title'], 80)} - {plain(job['company'], 50)}: {plain(job['reason'], 60)}"
            if sum(len(x) + 1 for x in lines) + len(line) > 1850:
                lines.append(f"... and {len(jobs) - n} more")
                break
            lines.append(line)
        await interaction.response.send_message("\n".join(lines), ephemeral=True)


def run(owner: int, channel_id: int, token: str, check_only: bool = False) -> str:
    """Run until Ctrl-C (with check_only: until the channel is checked). Returns what went wrong, or ""."""
    bots = []

    async def main() -> None:
        bots.append(Bot(owner, channel_id, check_only=check_only))
        async with bots[0]:
            await bots[0].start(token)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("[DISCORD] Stopped.")
    except discord.LoginFailure:
        return "Discord refused the token. Reset it in the Developer Portal and save the new one."
    return bots[0].problem if bots else ""
