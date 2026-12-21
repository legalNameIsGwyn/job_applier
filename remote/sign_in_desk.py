"""Jobs that need a sign-in, in Discord: you get the links, the documents and answers to copy, and apply yourself. Nothing is opened or filled."""

import asyncio
import io

import discord

from applying.answers.ssn import is_ssn
from applying.park_reasons import BOT_CHECK, BY_HAND, SUBMIT_CAPTCHA
from db.remote import finish_by_hand
from db.sign_in_sites import site
from remote import inbox, program
from remote.documents import attachments
from remote.indeed_desk import code
from remote.messages import add_button, AMBER, button_id, name_of, plain, STYLE
from runtime import daily_limits, run_log

SAVED = {"applied": "✅ Applied", "closed": "Closed"}


def is_link(url: str) -> bool:
    return str(url).startswith(("http://", "https://")) and len(url) <= 512


def answers_for(job: dict, need: dict) -> list[list[str]]:
    """The usual answers, then what you answered for this job before. Never your social security number."""
    own = [[i["label"], i["answer"]] for i in inbox.questions(job) if i.get("answer")]
    return [[q, a] for q, a in need["answers"] + own if not is_ssn(q)]


def why_yours(job: dict) -> str:
    if job.get("by_hand") or job.get("reason") == BY_HAND:
        return "✋ You send this one yourself, so I don't open it again."
    if job.get("reason") in (BOT_CHECK, SUBMIT_CAPTCHA):
        return "🤖 The site showed a bot check, so I don't open it again."
    if job.get("bot_site"):
        name = site(job.get("link"))
        return (f"🤖 {plain(name or 'This site', 80)} stopped the bot before, so I don't open its jobs."
                + (f" To let me try it again: `python -m tools.signin clear {name}`" if name else ""))
    return "🔑 This one needs you to sign in, so I don't open it."


def hand_card(job: dict, need: dict, waiting: int = 0) -> tuple[discord.Embed, discord.ui.View]:
    parts = [f"**{plain(job['company'], 100)}** · score {job['score']:g} · {job['profile']}",
             why_yours(job)]
    parts[-1] += " Apply there yourself, in any browser, with what is here. Then tell me how it went."
    if not need["documents"]:
        parts.append("⚠️ No resume and cover letter for this job" + (f": {plain(need['problem'], 250)}" if need["problem"] else " yet."))
    elif need["problem"]:
        parts.append(f"⚠️ {plain(need['problem'], 250)}")
    answers = answers_for(job, need)
    if answers:
        lines, room = ["**Answers to copy** (all of them, with your work history, are in answers.txt)"], 3000
        for question, answer in answers:
            line = f"{plain(question, 100)}\n{code(answer, 200)}"
            room -= len(line) + 1
            if room < 0:
                break
            lines.append(line)
        parts.append("\n".join(lines))
    embed = discord.Embed(title=plain(job["title"], 200), description="\n\n".join(parts)[:4096], colour=AMBER)
    if waiting:
        embed.set_footer(text=f"{waiting} more waiting after this one")
    view = discord.ui.View(timeout=None)
    if is_link(job["link"]):
        view.add_item(discord.ui.Button(label="Open the application page", url=job["link"], row=0))
    if is_link(job["job_url"]) and job["job_url"] != job["link"]:
        view.add_item(discord.ui.Button(label="Open the posting", url=job["job_url"], row=0))
    add_button(view, "I applied", STYLE.success, button_id("handapplied", job), 1)
    add_button(view, "It's closed", STYLE.secondary, button_id("handclosed", job), 1)
    if not need["documents"]:
        add_button(view, "Make the documents", STYLE.primary, button_id("handdocs", job), 1)
    add_button(view, "Later", STYLE.secondary, button_id("later", job), 2)
    add_button(view, "Skip this job", STYLE.secondary, button_id("skip", job), 2)
    return embed, view


def answers_file(job: dict, need: dict) -> discord.File:
    text = "\n\n".join([f"{job['title']} - {job['company']}", f"Application page: {job['link']}\nPosting: {job['job_url']}",
                        *(f"{q}\n{a}" for q, a in answers_for(job, need)), "WORK HISTORY AND EDUCATION", need["history"]])
    return discord.File(io.BytesIO(text.encode("utf-8")), filename="answers.txt")


class SignInDesk:
    def __init__(self, bot):
        self.bot, self.making = bot, None

    async def show(self, job: dict, waiting: int = 0):
        """Post the documents and the card. Returns the card's message."""
        need = await program.what_you_need(job)
        await self.send_files(job, need)
        embed, view = hand_card(job, need, waiting)
        run_log.log("DISCORD", "sign-in job handed over", job=job["job_url"], documents=len(need["documents"]), answers=len(need["answers"]), problem=need["problem"] or None)
        return await self.bot.ping(embed=embed, view=view, files=[answers_file(job, need)])

    async def send_files(self, job: dict, need: dict) -> bool:
        files = attachments(need["documents"])
        if files:
            await self.bot.channel.send(f"📎 Resume and cover letter for {name_of(job)}:", files=files)
        return bool(files)

    async def finish(self, interaction, job: dict, status: str) -> None:
        if not finish_by_hand(job["id"], status):
            return await interaction.response.send_message("That couldn't be saved: the job isn't parked any more.", ephemeral=True)
        run_log.log("DISCORD", "applied by hand" if status == "applied" else "closed by hand", job=job["job_url"])
        if status == "applied":
            daily_limits.record_apply(job["profile"], job["ats"])
        await interaction.response.edit_message(content=f"{SAVED[status]}: {name_of(job)}", embed=None, view=None, attachments=[])
        self.bot.soon()

    async def make(self, interaction, job: dict) -> None:
        if self.making and not self.making.done():
            return await interaction.response.send_message("I'm still making the documents of another job. Try again in a few minutes.", ephemeral=True)
        await interaction.response.send_message(f"Making the resume and cover letter for {name_of(job)}. This can take a few minutes, and I post them here.")
        self.making = asyncio.create_task(self.make_and_send(job))

    async def make_and_send(self, job: dict) -> None:
        need = await program.what_you_need(job, make=True)
        if not await self.send_files(job, need):
            await self.bot.channel.send(f"⚠️ No documents for {name_of(job)}: {plain(need['problem'] or 'something went wrong, look at the log', 300)}")
