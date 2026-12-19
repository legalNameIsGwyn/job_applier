"""The Discord side: posts parked jobs to one channel and takes answers from one person. It never opens a browser or submits.

Every button carries what it is for in its id (hanap:ACTION:job:version:question[:choice]), so buttons keep working after
the bot is restarted. Anyone but the owner, or any other channel, is turned away before anything is read.
"""

import asyncio
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import tasks

from db.models import utcnow
from db.remote import parked, skip_parked
from remote import inbox, settings
from runtime import run_log

STATE = "discord_messages.json"     # which message shows which job
POLL_SECONDS, POSTS_PER_ROUND = 20, 5
QUIET_REASONS = {"held by a filter"}   # parked by a rule, not waiting for an answer
NEEDED_RIGHTS = ("view_channel", "send_messages", "embed_links", "read_message_history")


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
        mark = "🖥️" if not item["here"] else "❔" if item["answer"] is None else "✅"
        line = f"{mark} {n}. {plain(item['label'], 160)}"
        if item["answer"] is not None:
            line += f"\n> {plain(item['answer'], 120)}"
        elif item.get("draft"):
            line += "  *(draft to read)*"
        if sum(len(x) + 1 for x in lines) + len(line) > 3600:
            lines.append("...")
            break
        lines.append(line)
    if any(not i["here"] for i in items):
        lines.append("🖥️ = has to be done at the computer.")
    if any(i["here"] for i in items) and not open_count:
        lines.append("**Everything you can answer here is answered.** Your answers are used the next time this job is opened.")
    embed = discord.Embed(title=plain(job["title"], 200), description="\n".join(lines)[:4096],
                          colour=0xE0A030 if open_count else 0x3BA55D if items else 0x808080)
    view = discord.ui.View(timeout=None)
    if any(i["here"] for i in items):
        first = inbox.next_open(items)
        _button(view, f"Answer ({open_count} left)" if open_count else "Change an answer", discord.ButtonStyle.primary,
                button_id("show", job, first if first is not None else next(n for n, i in enumerate(items) if i["here"])))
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
    if not item["here"]:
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
        job, items = await self.load(interaction, app_id, version, None if action in ("skip", "skipyes") else number)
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
