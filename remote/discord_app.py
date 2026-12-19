"""The Discord side: posts parked jobs to one channel and takes answers from one person.

"Fill it and show me" starts remote/send_one.py, one job at a time. That program fills the form and waits; only your tap on
Approve, under the pictures of that very form, lets it click Submit. The bot itself never opens a browser.

Every button carries what it is for in its id (hanap:ACTION:job:version:question[:choice]), so buttons keep working after
the bot is restarted. Anyone but the owner, or any other channel, is turned away before anything is read.
"""

import asyncio
import io
import os
import sys
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import tasks

import config.apply_settings as _cfg
from config.settings import PROJECT_DIR

from db.models import utcnow
from db.remote import parked, skip_parked
from remote import inbox, settings
from remote.send_one import folder_for
from runtime import run_log
from runtime.exit_codes import EXIT_LOCKED

STATE = "discord_messages.json"     # which message shows which job
POLL_SECONDS, POSTS_PER_ROUND = 20, 5
QUIET_REASONS = {"held by a filter"}   # parked by a rule, not waiting for an answer
NEEDED_RIGHTS = ("view_channel", "send_messages", "embed_links", "attach_files", "read_message_history")
LOCKED_WAIT_SECONDS = 60    # apply.py is using the browser: try again after this long
OUTCOMES = {"applied": "✅ Submitted", "submitted-unverified": "⚠️ Submitted, not confirmed", "closed": "Closed", "parked": "Parked again",
            "not-sent": "Not submitted", "error": "⚠️ Something went wrong"}


def plain(text: str, limit: int) -> str:
    """Text from a job page, made harmless: no formatting, no pings, not too long."""
    text = " ".join(str(text or "").split())
    text = text if len(text) <= limit else text[:limit - 3] + "..."
    return discord.utils.escape_mentions(discord.utils.escape_markdown(text))


def button_id(action: str, job: dict, number: int = 0, choice: int | None = None) -> str:
    return f"hanap:{action}:{job['id']}:{inbox.version(job)}:{number}" + ("" if choice is None else f":{choice}")


def _button(view, label: str, style, custom_id: str) -> None:
    view.add_item(discord.ui.Button(label=label, style=style, custom_id=custom_id))


def job_message(job: dict, items: list[dict]) -> tuple[discord.Embed, discord.ui.View]:
    """The message in the channel: the job, its questions and your answers so far."""
    open_count = sum(i["here"] and i["answer"] is None for i in items)
    lines = [f"**{plain(job['company'], 100)}** · score {job['score']:g} · {job['profile']}",
             f"Waiting because: {plain(job['reason'], 100)}" + (f" ({plain(job['detail'], 150)})" if job["detail"] and not items else "")]
    for n, item in enumerate(items, 1):
        mark = "⚠️" if item["doubt"] else "🖥️" if not item["here"] else "❔" if item["answer"] is None else "✅"
        line = f"{mark} {n}. {plain(item['label'], 160)}"
        if item["answer"] is not None:
            line += f"\n> {plain(item['answer'], 120)}"
        elif item.get("draft"):
            line += "  *(draft to read)*"
        if sum(len(x) + 1 for x in lines) + len(line) > 3600:
            lines.append("...")
            break
        lines.append(line)
    if any(not i["here"] and not i["doubt"] for i in items):
        lines.append("🖥️ = has to be done at the computer.")
    if any(i["here"] for i in items) and not open_count:
        lines.append("**Everything you can answer here is answered.** Tap the green button: nothing is submitted until you approve it.")
    embed = discord.Embed(title=plain(job["title"], 200), description="\n".join(lines)[:4096],
                          colour=0xE0A030 if open_count else 0x3BA55D if items else 0x808080)
    view = discord.ui.View(timeout=None)
    if any(i["here"] for i in items):
        first = inbox.next_open(items)
        _button(view, f"Answer ({open_count} left)" if open_count else "Change an answer", discord.ButtonStyle.primary,
                button_id("show", job, first if first is not None else next(n for n, i in enumerate(items) if i["here"])))
    if not open_count:
        _button(view, "Fill it and show me" if items else "Try it again", discord.ButtonStyle.success, button_id("fill", job))
    _button(view, "Skip this job", discord.ButtonStyle.secondary, button_id("skip", job))
    if str(job["link"]).startswith(("http://", "https://")) and len(job["link"]) <= 512:
        view.add_item(discord.ui.Button(label="Open the posting", url=job["link"]))
    return embed, view


def question_message(job: dict, items: list[dict], number: int, note: str = "") -> tuple[discord.Embed, discord.ui.View]:
    """One question, shown only to you, with the ways to answer it."""
    item, style, view = items[number], discord.ButtonStyle, discord.ui.View(timeout=None)
    parts = [note] if note else []
    parts.append(f"**{plain(item['label'], 1500)}**")
    if item["kind"] == "checkbox":
        parts.append("A required box on the form. Yes ticks it for you, No leaves it.")
    if item["answer"] is not None:
        parts.append(f"Your answer: {plain(item['answer'], 800)}")
    if item["doubt"]:
        parts.append(f"{plain(item['why'], 400)}\n\nNothing to answer: you see the filled form before you approve it.")
    elif not item["here"]:
        parts.append(f"This one has to be done at the computer ({plain(item.get('why') or 'it is on the form more than once', 150)}).")
    elif item.get("draft"):
        parts.append(f"The model's draft:\n>>> {plain(item['draft'], 1500)}")
        _button(view, "Use the draft", style.success, button_id("draft", job, number))
    if item["here"] and inbox.can_pick(item):
        if len(item["choices"]) <= 5 and all(0 < len(c) <= 80 for c in item["choices"]):
            for i, choice in enumerate(item["choices"]):
                _button(view, choice, style.primary, button_id("pick", job, number, i))
        else:
            view.add_item(discord.ui.Select(custom_id=button_id("menu", job, number), placeholder="Choose one",
                          options=[discord.SelectOption(label=(c or "(blank)")[:100], value=str(i)) for i, c in enumerate(item["choices"])]))
    elif item["here"]:
        _button(view, "Write my own" if item.get("draft") else "Type the answer", style.primary, button_id("type", job, number))
    if len(items) > 1:
        _button(view, "Next question", style.secondary, button_id("show", job, (number + 1) % len(items)))
    embed = discord.Embed(title=f"Question {number + 1} of {len(items)}", description="\n\n".join(parts)[:4096], colour=0x5865F2)
    return embed, view


def approval_message(job: dict, state: dict) -> tuple[discord.Embed, discord.ui.View, str]:
    """The filled form, for you to approve: a short list of the answers, the buttons, and the full list as text."""
    full = [f"{job['title']} - {job['company']}", job["link"], ""]
    full += [f"[page {a['page']}] {a['label']}\n    {a['value']}   ({a['source']})" for a in state["answers"]]
    lines = [f"**{plain(job['company'], 100)}** · {plain(job['link'], 200)}"]
    if state["doubts"]:
        full += ["", "LOOK AT THESE"] + [f"{label}\n    {why}" for label, why in state["doubts"]]
        lines += ["⚠️ **Look at these:**"] + [f"• {plain(label, 100)}: {plain(why, 200)}" for label, why in state["doubts"][:8]]
    lines.append(f"**{len(state['answers'])} answers** (all of them, in full, are in answers.txt)")
    for a in state["answers"]:
        line = f"• {plain(a['label'], 90)}: {plain(a['value'], 110)}" + (" *(drafted)*" if a["source"] == "draft" else "")
        if sum(len(x) + 1 for x in lines) + len(line) > 3500:
            lines.append("• ...")
            break
        lines.append(line)
    if state.get("left_out"):
        lines.append(f"{state['left_out']} more picture(s) didn't fit.")
    if not state["shots"]:
        lines.append("⚠️ The page couldn't be pictured: check the answers in the file.")
    lines.append(f"No answer by <t:{int(state['until'])}:t> = nothing is submitted.")
    embed = discord.Embed(title=f"Submit this? {plain(job['title'], 180)}", description="\n".join(lines)[:4096], colour=0xE0A030)
    view = discord.ui.View(timeout=None)
    _button(view, "Approve and submit", discord.ButtonStyle.success, f"hanap:yes:{job['id']}:{state['token']}:0")
    _button(view, "Don't submit", discord.ButtonStyle.danger, f"hanap:no:{job['id']}:{state['token']}:0")
    return embed, view, "\n".join(full)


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


class Bot(discord.Client):
    def __init__(self, owner: int, channel_id: int, folder=settings.DATA, check_only: bool = False):
        intents = discord.Intents.none()
        intents.guilds = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.owner, self.channel_id, self.folder, self.check_only = owner, channel_id, folder, check_only
        self.problem, self.channel = "", None
        self.queue: list[int] = []            # jobs to fill, in the order you asked
        self.worker: asyncio.Task | None = None
        self.tree = app_commands.CommandTree(self)

        @self.tree.command(name="parked", description="Every parked job, and what it waits for")
        async def parked_command(interaction: discord.Interaction) -> None:
            await self.list_parked(interaction)

        state = settings.read(STATE, folder)
        self.since = datetime.fromisoformat(state["since"]) if state.get("since") else utcnow()
        self.posted: dict = state.get("posted") or {}    # job id -> {"message", "version", "shown"}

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

    async def give_up(self, why: str) -> None:
        self.problem = why
        await self.close()

    def save(self) -> None:
        settings.write(STATE, {"since": self.since.isoformat(), "posted": self.posted}, self.folder)

    # ---- posting
    @tasks.loop(seconds=POLL_SECONDS)
    async def watch(self) -> None:
        try:
            await self.refresh()
        except Exception as e:   # Discord or the internet is away, or the database is busy: try again next round
            print(f"[DISCORD] This round failed, trying again: {type(e).__name__}: {e}", flush=True)
            run_log.log("ERROR", "discord round", error=type(e).__name__, message=str(e)[:300])

    async def refresh(self) -> None:
        """Post newly parked jobs, and bring the messages of the others up to date."""
        jobs, new = {str(j["id"]): j for j in parked()}, 0
        for key in [k for k in self.posted if k not in jobs]:
            job = next(iter(parked(int(key))), None)
            await self.edit(key, f"{plain(job['title'], 200)} - {plain(job['company'], 100)}: {job['status']}" if job else "This job is gone from the database.")
            del self.posted[key]
            self.save()
        for key, job in jobs.items():
            seen, version, items = self.posted.get(key), inbox.version(job), inbox.questions(job)
            shown = str([(i["answer"], i["here"]) for i in items])
            if seen and seen["version"] == version:
                if seen["shown"] != shown:
                    embed, view = job_message(job, items)
                    await self.edit(key, embed=embed, view=view)
                    seen["shown"] = shown
                    self.save()
                continue
            if not seen and not items and (job["reason"] in QUIET_REASONS or job["updated_at"] < self.since):
                continue   # parked before the bot existed and nothing to answer: /parked lists it
            if new >= POSTS_PER_ROUND:
                continue
            if seen:
                await self.edit(key, f"{plain(job['title'], 200)}: tried again, its newer message is below.")
            embed, view = job_message(job, items)
            message = await self.channel.send(embed=embed, view=view)
            self.posted[key] = {"message": message.id, "version": version, "shown": shown}
            self.save()
            run_log.log("DISCORD", "posted", job=job["job_url"], questions=len(items))
            new += 1

    async def edit(self, key: str, content: str | None = None, embed=None, view=None) -> None:
        try:
            await self.channel.get_partial_message(self.posted[key]["message"]).edit(content=content, embed=embed, view=view)
        except discord.NotFound:
            pass   # you deleted the message

    # ---- answering
    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.type is not discord.InteractionType.component:
            return
        parts = str((interaction.data or {}).get("custom_id", "")).split(":")
        if parts[0] != "hanap" or len(parts) < 5:
            return
        if not self.allowed(interaction):
            return await self.refuse(interaction)
        action, app_id, version, number = parts[1], int(parts[2]), parts[3], int(parts[4])
        if action in ("yes", "no"):
            return await self.decide(interaction, app_id, version, action == "yes")
        job, items = await self.load(interaction, app_id, version, None if action in ("skip", "skipyes", "fill") else number)
        if job is None:
            return
        if action == "show":
            await self.show(interaction, job, items, number)
        elif action in ("pick", "menu"):
            choice = int(parts[5] if action == "pick" else interaction.data["values"][0])
            await self.answer(interaction, app_id, version, number, items[number]["choices"][choice])
        elif action == "draft":
            await self.answer(interaction, app_id, version, number, items[number].get("draft") or "")
        elif action == "type":
            await interaction.response.send_modal(TypeAnswer(self, job, items[number], number))
        elif action == "fill":
            await self.ask_fill(interaction, job, items)
        elif action == "skip":
            view = discord.ui.View(timeout=None)
            _button(view, "Yes, skip it for good", discord.ButtonStyle.danger, button_id("skipyes", job))
            await interaction.response.send_message(f"Skip **{plain(job['title'], 200)}** at {plain(job['company'], 100)}?", view=view, ephemeral=True)
        elif action == "skipyes":
            done = skip_parked(app_id)
            run_log.log("DISCORD", "skipped", job=job["job_url"], done=done)
            await interaction.response.edit_message(content="Skipped." if done else "It isn't parked any more.", view=None)

    async def load(self, interaction, app_id: int, version: str, number: int | None):
        """The job a button belongs to, read again from the database. (None, None) = it is out of date, and you were told."""
        job = next(iter(parked(app_id)), None)
        items = inbox.questions(job) if job else []
        if job is None or job["status"] != "parked" or inbox.version(job) != version or (number is not None and not 0 <= number < len(items)):
            await interaction.response.send_message("That message is out of date: the job was tried again or isn't parked any more.", ephemeral=True)
            return None, None
        return job, items

    async def show(self, interaction, job: dict, items: list[dict], number: int, note: str = "") -> None:
        embed, view = question_message(job, items, number, note)
        await self.private(interaction, embed, view)

    async def private(self, interaction, embed, view=None) -> None:
        """One message only you see, that moves from question to question."""
        if interaction.message is not None and interaction.message.flags.ephemeral:
            await interaction.response.edit_message(content=None, embed=embed, view=view)
        elif view is None:
            await interaction.response.send_message(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    async def answer(self, interaction, app_id: int, version: str, number: int, text: str) -> None:
        job, items = await self.load(interaction, app_id, version, number)
        if job is None:
            return
        if inbox.save_answer(job, items[number], text) is None:
            return await self.show(interaction, job, items, number, "⚠️ That isn't one of the choices, so nothing was saved.")
        run_log.log("DISCORD", "answered", job=job["job_url"], question=items[number]["label"])
        job = next(iter(parked(app_id)))
        items = inbox.questions(job)
        following = inbox.next_open(items, number)
        if following is not None:
            return await self.show(interaction, job, items, following, "✅ Saved.")
        await self.private(interaction, discord.Embed(title="✅ All answered", description="Your answers are saved for this job.", colour=0x3BA55D))

    # ---- filling and sending
    async def ask_fill(self, interaction, job: dict, items: list[dict]) -> None:
        if inbox.next_open(items) is not None:
            return await interaction.response.send_message("Answer its questions first.", ephemeral=True)
        if job["id"] in self.queue:
            return await interaction.response.send_message("It is already being filled, or next in line.", ephemeral=True)
        self.queue.append(job["id"])
        ahead = len(self.queue) - 1
        await interaction.response.send_message("Filling it now. The pictures come here in a few minutes." if not ahead else f"In line: {ahead} before it.", ephemeral=True)
        if self.worker is None or self.worker.done():
            self.worker = asyncio.create_task(self.work())

    async def work(self) -> None:
        """Fill the jobs in line, one after the other."""
        while self.queue:
            try:
                await self.fill(self.queue[0])
            except Exception as e:
                print(f"[DISCORD] Filling failed: {type(e).__name__}: {e}", flush=True)
                run_log.log("ERROR", "discord fill", application=self.queue[0], error=type(e).__name__, message=str(e)[:300])
            finally:
                self.queue.pop(0)

    async def start_fill(self, job: dict):
        """Start remote/send_one.py for this job. Its output goes to a file next to its pictures."""
        folder = folder_for(job["id"])
        folder.parent.mkdir(parents=True, exist_ok=True)
        with open(folder.parent / f"{job['id']}.log", "w", encoding="utf-8") as output:
            return await asyncio.create_subprocess_exec(sys.executable, "-m", "remote.send_one", str(job["id"]), "--profile", job["profile"], cwd=str(PROJECT_DIR),
                                                        stdin=asyncio.subprocess.DEVNULL, stdout=output, stderr=output, env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    async def fill(self, app_id: int) -> None:
        told = False
        while True:
            job = next(iter(parked(app_id)), None)
            if job is None or job["status"] != "parked":
                return
            settings.write("state.json", {"token": "", "state": "starting"}, folder_for(app_id))   # forget the try before this one
            process, message, token = await self.start_fill(job), None, ""
            while process.returncode is None:
                state = settings.read("state.json", folder_for(app_id))
                if state.get("state") == "waiting" and state["token"] != token:
                    token = state["token"]
                    message = await self.ask_approval(job, state)
                try:
                    await asyncio.wait_for(process.wait(), timeout=2)
                except asyncio.TimeoutError:
                    pass
            if process.returncode != EXIT_LOCKED:
                break
            if not told:
                told = True
                await self.channel.send(f"{plain(job['title'], 150)}: apply.py is using the browser. It is filled as soon as that run ends.")
            await asyncio.sleep(LOCKED_WAIT_SECONDS)
        state = settings.read("state.json", folder_for(app_id))
        result, detail = (state.get("result") or "error", state.get("detail") or "") if state.get("state") == "done" else \
            ("error", "the program that fills the form stopped. If you had approved it, check your email before trying again")
        text = f"**{OUTCOMES.get(result, result)}**: {plain(job['title'], 150)} - {plain(job['company'], 100)}" + (f" ({plain(detail, 300)})" if detail else "")
        run_log.log("DISCORD", "result", job=job["job_url"], result=result)
        if message is not None:
            try:
                await message.edit(content=text, view=None)
            except discord.HTTPException:
                pass
        after = [discord.File(state["after"])] if state.get("after") and os.path.exists(state["after"]) else []
        await self.channel.send(text, files=after)

    async def ask_approval(self, job: dict, state: dict):
        embed, view, full = approval_message(job, state)
        files = [discord.File(str(folder_for(job["id"]) / name)) for name in state["shots"] if (folder_for(job["id"]) / name).exists()]
        files.append(discord.File(io.BytesIO(full.encode("utf-8")), filename="answers.txt"))
        me = discord.Object(self.owner)   # it waits only REMOTE_APPROVAL_MINUTES, so this one does notify you
        message = await self.channel.send(f"<@{self.owner}>", embed=embed, view=view, files=files, allowed_mentions=discord.AllowedMentions(users=[me]))
        run_log.log("DISCORD", "asked for approval", job=job["job_url"], pictures=len(state["shots"]), minutes=getattr(_cfg, "REMOTE_APPROVAL_MINUTES", 15))
        return message

    async def decide(self, interaction, app_id: int, token: str, approve: bool) -> None:
        """Your tap under a filled form. It counts only for the try it was shown for, once."""
        folder = folder_for(app_id)
        state = settings.read("state.json", folder)
        if state.get("state") != "waiting" or not token or state.get("token") != token or settings.read("reply.json", folder).get("token") == token:
            return await interaction.response.send_message("That form isn't waiting any more. Nothing was done.", ephemeral=True)
        settings.write("reply.json", {"token": token, "approve": approve}, folder)
        run_log.log("DISCORD", "approved" if approve else "declined", application=app_id)
        await interaction.response.edit_message(content="Approved. Submitting..." if approve else "Not submitting it.", view=None)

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
