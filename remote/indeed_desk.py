"""/indeed: goes through Indeed's own jobs with you. You apply on Indeed yourself; nothing here opens or fills an Indeed page.

remote/indeed_jobs.py prepares the jobs in a terminal window. This shows them one at a time, with the link, the documents and answers
to copy, and saves what you say you did. Buttons keep working after a restart: their ids hold the job and the profile
(indeed:ACTION:job:profile), and what you did is saved right here, not by the program in the window.
"""

import asyncio
import re
import secrets
import time

import discord

from applying.links.ats_detect import detect_ats
from db.by_hand import is_open, save_by_hand, url_of
from db.writes import set_apply_url
from remote import program, settings
from remote.documents import attachments
from remote.indeed_jobs import FOLDER
from remote.messages import add_button, BLUE, name_of, plain, STYLE
from runtime import daily_limits, run_log
from runtime.run_lock import still_running

STATE = "discord_indeed.json"    # which /indeed is on, the job you see, and the ones you are through with
LOOK_SECONDS = 2
START_SECONDS = 60               # after a restart of the bot: the program must have said something by then
SAVED = {"applied": "✅ Applied", "closed": "Closed", "skipped": "Skipped for good"}
NOT_EMPLOYER = {"linkedin", "indeed", "jobboard", None}


def button_id(action: str, card: dict) -> str:
    return f"indeed:{action}:{card['id']}:{card['profile']}"


def code(text: str, limit: int) -> str:
    """Text to copy. Inside `...` nothing is formatted and nobody is pinged, so it stays exactly as it is."""
    return "`" + " ".join(str(text).split()).replace("`", "'")[:limit] + "`"


def job_card(card: dict, left: int) -> tuple[discord.Embed, discord.ui.View]:
    about = " · ".join(plain(x, 100) for x in (card["location"], card["salary"], f"score {card['score']:g}") if x)
    parts = [f"**{plain(card['company'], 100)}**\n{about}"]
    if card["answers"]:
        parts.append("**Answers to copy**\n" + "\n".join(f"{plain(q, 100)}\n{code(a, 200)}" for q, a in card["answers"]))
    if not card["documents"]:
        parts.append(f"⚠️ No documents: {plain(card['problem'] or 'they could not be found', 250)}")
    elif card["problem"]:
        parts.append(f"⚠️ {plain(card['problem'], 250)}")
    parts.append("Apply on Indeed with the resume above, check everything, send it, and then tell me what happened.")
    embed = discord.Embed(title=plain(card["title"], 200), url=card["link"], description="\n\n".join(parts)[:4096], colour=BLUE)
    embed.set_footer(text=f"{left} more after this one" if left else "This is the last one")
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label="Open on Indeed", url=card["link"], row=0))
    add_button(view, "I applied", STYLE.success, button_id("applied", card), 0)
    add_button(view, "Later", STYLE.secondary, button_id("later", card), 0)
    add_button(view, "It's closed", STYLE.secondary, button_id("closed", card), 1)
    add_button(view, "It's on the employer's site", STYLE.secondary, button_id("link", card), 1)
    add_button(view, "Skip this job", STYLE.danger, button_id("skip", card), 1)
    add_button(view, "Stop for now", STYLE.secondary, button_id("stop", card), 2)
    return embed, view


class EmployerLink(discord.ui.Modal):
    """The pop-up for the employer's own link."""

    def __init__(self, desk: "IndeedDesk", job_id: int, profile: str):
        super().__init__(title="The employer's application page", timeout=3600)
        self.desk, self.job_id, self.profile = desk, job_id, profile
        self.box = discord.ui.TextInput(label="Link", placeholder="https://...", max_length=1500)
        self.add_item(self.box)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not self.desk.bot.allowed(interaction):
            return await self.desk.bot.refuse(interaction)
        await self.desk.save_link(interaction, self.job_id, self.profile, self.box.value.strip())


class IndeedDesk:
    def __init__(self, bot, folder=None):
        self.bot, self.folder = bot, folder or FOLDER
        self.window, self.task, self.started = None, None, time.time()
        kept = settings.read(STATE, bot.folder)
        self.session: str = kept.get("session") or ""      # "" = /indeed is off
        self.shown: dict | None = kept.get("shown")        # {"id", "message", "name"}: the job you are on
        self.done: list = kept.get("done") or []           # the jobs of this /indeed you are through with

    @property
    def on(self) -> bool:
        return bool(self.session)

    def save(self) -> None:
        settings.write(STATE, {"session": self.session, "shown": self.shown, "done": self.done}, self.bot.folder)

    def tell(self, stop: bool = False) -> None:
        """Let the program in the window know how far you are."""
        settings.write("taken.json", {"session": self.session, "done": self.done, "stop": stop}, self.folder)

    # ---- starting and stopping
    async def begin(self, interaction, profile: str, jobs: int) -> None:
        if not self.bot.allowed(interaction):
            return await self.bot.refuse(interaction)
        if self.on:
            return await interaction.response.send_message("/indeed is already on. `/next` shows the current job again, `/stop` ends it.", ephemeral=True)
        self.session, self.shown, self.done, self.started = secrets.token_hex(6), None, [], time.time()
        self.tell()
        try:
            self.window = program.indeed(profile, jobs, self.session)
        except Exception:
            self.session = ""
            raise
        self.save()
        run_log.log("DISCORD", "indeed", profile=profile, jobs=jobs)
        await interaction.response.send_message(f"▶️ Getting Indeed jobs ready for **{plain(profile, 50)}**, best score first. Making the documents of the first one can take a few minutes. "
                                                "You apply on Indeed yourself. Parked jobs wait until we are done.")
        self.follow()

    def follow(self) -> None:
        if self.on and (self.task is None or self.task.done()):
            self.task = asyncio.create_task(self.watch())

    async def watch(self) -> None:
        while self.on:
            try:
                await self.look()
            except Exception as e:   # Discord or the internet is away: try again
                print(f"[DISCORD] /indeed, trying again: {type(e).__name__}: {e}", flush=True)
                run_log.log("ERROR", "discord indeed", error=type(e).__name__, message=str(e)[:300])
            await asyncio.sleep(LOOK_SECONDS)

    def stop(self) -> str:
        if not self.on:
            return "/indeed isn't on."
        self.tell(stop=True)
        if self.window:
            self.window.stop()
        run_log.log("DISCORD", "stop indeed")
        self.off()
        return "⏹️ Stopped /indeed. The jobs you didn't get to stay on the list, and the buttons of the last one still work."

    def off(self) -> None:
        self.session, self.shown, self.done, self.window = "", None, [], None
        self.save()
        self.bot.soon()   # parked jobs can be asked about again

    # ---- showing the next job
    async def look(self) -> None:
        """Show the next job that is ready, or say that it is over."""
        session = self.session
        state = settings.read("state.json", self.folder)
        state = state if state.get("session") == session else {}
        if self.shown and not is_open(self.shown["id"]):   # handled some other way meanwhile
            self.through(self.shown["id"])
        if self.shown:
            return
        card = next((c for c in state.get("ready") or [] if c["id"] not in self.done), None)
        if card and not is_open(card["id"]):
            return self.through(card["id"])
        if card:
            return await self.show(card, len([c for c in state["ready"] if c["id"] not in self.done]) - 1 + state.get("left", 0))
        if state.get("state") == "done":
            why = "I couldn't go on: " + plain(state.get("detail") or "look at the terminal window", 300) if state.get("result") == "error" else \
                "⏹️ Stopped." if state.get("result") == "stopped" else \
                "No recent Indeed job needs you to apply by hand. `find.py` looks for new ones." if state.get("detail") == "none" else "✅ That's all of the Indeed jobs for now. The ones you set to Later come back with the next `/indeed`."
        elif self.ended(state):
            why = "The program that prepares the jobs has ended. Type `/indeed` to go on."
        else:
            return
        if self.session == session:
            await self.bot.ping(content=why)
            self.off()

    def ended(self, state: dict) -> bool:
        """Is the program in the window gone, without having said so?"""
        if state:
            return not still_running(state)
        return self.window.poll() is not None if self.window else time.time() - self.started > START_SECONDS

    async def show(self, card: dict, left: int) -> None:
        session, (embed, view) = self.session, job_card(card, left)
        files = attachments(card["documents"])
        if files:
            await self.bot.channel.send(f"📎 Resume and cover letter for {name_of(card)}:", files=files)
        message = await self.bot.ping(embed=embed, view=view)
        if self.session != session:
            return   # you stopped it meanwhile; the buttons still work
        self.shown = {"id": card["id"], "message": message.id, "name": name_of(card)}
        self.save()
        run_log.log("DISCORD", "indeed job", job=card["link"], documents=len(card["documents"]), answers=len(card["answers"]))

    async def show_again(self, interaction) -> None:
        if self.shown is None:
            return await interaction.response.send_message("The next Indeed job is still being prepared.", ephemeral=True)
        old, self.shown = self.shown, None
        self.save()
        await interaction.response.send_message("Here it is:", ephemeral=True)
        await self.bot.edit(old["message"], f"{old['name']}: moved down")

    def through(self, job_id: int) -> None:
        """You are done with this job: the next one can come."""
        if not self.on:
            return
        if job_id not in self.done:
            self.done.append(job_id)
        if self.shown and self.shown["id"] == job_id:
            self.shown = None
        self.save()
        self.tell()

    # ---- your taps
    def card(self, job_id: int) -> dict:
        """What was prepared for a job, as long as its files are there."""
        return next((c for c in settings.read("state.json", self.folder).get("ready") or [] if c["id"] == job_id), {})

    async def finish(self, interaction, job_id: int, text: str) -> None:
        card = self.card(job_id)
        await interaction.response.edit_message(content=f"{text}: {name_of(card)}" if card else text, embed=None, view=None)
        self.through(job_id)

    async def tapped(self, interaction, action: str, job_id: int, profile: str) -> None:
        if action == "stop":
            return await interaction.response.send_message(self.stop())
        if action == "later":   # nothing is saved, so the next /indeed offers it again
            return await self.finish(interaction, job_id, "For later")
        if not is_open(job_id):
            await interaction.response.send_message("Something is already recorded for that job.", ephemeral=True)
            return self.through(job_id)
        if action == "link":
            return await interaction.response.send_modal(EmployerLink(self, job_id, profile))
        if action == "skip":
            view = discord.ui.View(timeout=None)
            add_button(view, "Yes, skip it for good", STYLE.danger, f"indeed:skipyes:{job_id}:{profile}")
            return await interaction.response.send_message("Skip this job?", view=view, ephemeral=True)
        status = {"applied": "applied", "closed": "closed", "skipyes": "skipped"}.get(action)
        if status is None:
            return
        if not save_by_hand(job_id, profile, status, "indeed", self.card(job_id).get("folder")):
            return await interaction.response.send_message("That couldn't be saved: the job is gone or already handled.", ephemeral=True)
        run_log.log("DISCORD", "indeed saved", job=job_id, status=status)
        if status == "applied":
            daily_limits.record_apply(profile, "indeed")
        shown = self.shown if action == "skipyes" else None   # that tap was on the question, not on the job's own message
        await self.finish(interaction, job_id, SAVED[status])
        if shown and shown["id"] == job_id:
            await self.bot.edit(shown["message"], f"{SAVED[status]}: {shown['name']}")

    async def save_link(self, interaction, job_id: int, profile: str, link: str) -> None:
        if not re.match(r"https?://[^\s/]+\.[^\s]+$", link) or detect_ats(link) in NOT_EMPLOYER:
            return await interaction.response.send_message("That isn't a link to an employer's own page, so nothing was saved. Tap the button to try again.", ephemeral=True)
        url = url_of(job_id)
        if not url or not is_open(job_id) or not set_apply_url(url, link):
            return await interaction.response.send_message("That couldn't be saved: the job is gone or already handled.", ephemeral=True)
        run_log.log("DISCORD", "indeed employer link", job=url, link=link)
        await self.finish(interaction, job_id, "🔗 Link saved, the next normal run (`/start`) can fill it")
