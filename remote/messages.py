"""What the bot's messages look like: a parked job with its question, a page that needs you, and a filled form to approve.

Every button carries what it is for in its id (hanap:ACTION:job:version or token:question[:choice]), so buttons keep working
after the bot is restarted.
"""

import discord

from applying.park_reasons import BOT_CHECK, NO_FORM, SIGN_IN, SUBMIT_UNCONFIRMED, TRY_AGAIN
from remote import inbox

BLUE, AMBER, GREEN, GREY = 0x5865F2, 0xE0A030, 0x3BA55D, 0x808080
STYLE = discord.ButtonStyle


def plain(text: str, limit: int) -> str:
    """Text from a job page, made harmless: no formatting, no pings, not too long."""
    text = " ".join(str(text or "").split())
    text = text if len(text) <= limit else text[:limit - 3] + "..."
    return discord.utils.escape_mentions(discord.utils.escape_markdown(text))


def button_id(action: str, job: dict, number: int = 0, choice: int | None = None) -> str:
    return f"hanap:{action}:{job['id']}:{inbox.version(job)}:{number}" + ("" if choice is None else f":{choice}")


def add_button(view, label: str, style, custom_id: str, row: int | None = None) -> None:
    view.add_item(discord.ui.Button(label=label, style=style, custom_id=custom_id, row=row))


def add_link(view, job: dict, row: int | None = None) -> None:
    if str(job["link"]).startswith(("http://", "https://")) and len(job["link"]) <= 512:
        view.add_item(discord.ui.Button(label="Open the posting", url=job["link"], row=row))


def name_of(job: dict) -> str:
    return f"{plain(job['title'], 150)} - {plain(job['company'], 100)}"


def _question(view, job: dict, items: list[dict], number: int) -> list[str]:
    """One question and the buttons that answer it (rows 0 and 1)."""
    item = items[number]
    parts = [f"❔ **{plain(item['label'], 1200)}**"]
    if item.get("nth"):
        parts.append(f"The form asks this more than once. This is number {item['nth']}." + (f"\nNext to it: {plain(item['beside'], 200)}" if item.get("beside") else ""))
    if item["kind"] == "checkbox":
        parts.append("A required box on the form. Yes ticks it for you, No leaves it.")
    if item["answer"] is not None:
        parts.append(f"Your answer now: {plain(item['answer'], 500)}")
    if item.get("draft"):
        parts.append(f"The model's draft:\n>>> {plain(item['draft'], 1500)}")
        add_button(view, "Use it", STYLE.success, button_id("draft", job, number), 0)
    if not inbox.can_pick(item):
        add_button(view, "Edit" if item.get("draft") else "Type the answer", STYLE.primary, button_id("type", job, number), 0)
        if inbox.can_draft(item):
            add_button(view, "Try again" if item.get("draft") else "Draft it for me", STYLE.secondary, button_id("note", job, number), 0)
    elif len(item["choices"]) <= 5 and all(0 < len(c) <= 80 for c in item["choices"]):
        for i, choice in enumerate(item["choices"]):
            add_button(view, choice, STYLE.primary, button_id("pick", job, number, i), 0)
    else:
        view.add_item(discord.ui.Select(custom_id=button_id("menu", job, number), placeholder="Choose one", row=1,
                      options=[discord.SelectOption(label=(c or "(blank)")[:100], value=str(i)) for i, c in enumerate(item["choices"])]))
    return parts


def drafting_message(job: dict, item: dict) -> discord.Embed:
    return discord.Embed(title=plain(job["title"], 200), colour=BLUE,
                         description=f"**{plain(job['company'], 100)}**\n\n❔ **{plain(item['label'], 1200)}**\n\n✍️ Writing a draft. I show it here, and nothing is saved until you use it.")


def stop_view(app_id: int, label: str = "Stop") -> discord.ui.View:
    """The Stop button of a form that is being filled."""
    view = discord.ui.View(timeout=None)
    add_button(view, label, STYLE.danger, f"hanap:stopfill:{app_id}:x:0")
    return view


def older_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    add_button(view, "Show older jobs", STYLE.primary, "hanap:older:0:x:0")
    return view


def left_over(items: list[dict]) -> list[str]:
    """What the form still needs and you can't answer here, with the reason."""
    left = [i for i in items if not i["here"] and not i["doubt"]]
    return [f"• {plain(i['label'], 120)}: {plain(i.get('why') or 'asked more than once, so answer it in the browser', 160)}" for i in left[:6]]


def run_view(now: bool = False) -> discord.ui.View:
    """The Stop button of a run. now=True: for when it should not finish its job first."""
    view = discord.ui.View(timeout=None)
    add_button(view, "Stop right now" if now else "Stop the run", STYLE.danger, "hanap:killrun:0:x:0" if now else "hanap:stoprun:0:x:0")
    return view


def job_message(job: dict, items: list[dict], number: int | None = None, waiting: int = 0, note: str = "", is_open: bool = False) -> tuple[discord.Embed, discord.ui.View]:
    """The one job you are asked about. number = the question to show; None = the first without an answer, if there is one.
    is_open: its form is open in the browser and goes on once you answered."""
    view = discord.ui.View(timeout=None)
    number = inbox.next_open(items) if number is None else number
    here = [n for n, i in enumerate(items) if i["here"]]
    parts = [f"**{plain(job['company'], 100)}** · score {job['score']:g} · {job['profile']}"] + ([note] if note else [])
    if is_open:
        parts.append("The form is open in the browser and waits for your answers.")
    if number is not None:
        parts.append(f"Question {here.index(number) + 1} of {len(here)}")
        parts += _question(view, job, items, number)
    elif here:
        lines = [f"✅ {plain(items[n]['label'], 120)}: {plain(items[n]['answer'], 120)}" for n in here[:15]]
        rest, go = left_over(items), "Go on with the form" if is_open else "Fill it and show me"
        if rest:
            lines += ["", "**Left for the browser:**", *rest]
        parts += ["\n".join(lines), f"Everything is answered. Tap **{go}** when you want me to {'go on with' if is_open else 'fill'} the form. Nothing is submitted until you approve it."]
        view.add_item(discord.ui.Select(custom_id=button_id("change", job), placeholder="Change an answer", row=1,
                      options=[discord.SelectOption(label=" ".join(items[n]["label"].split())[:100] or "?", value=str(n)) for n in here[:25]]))
        add_button(view, go, STYLE.success, button_id("fill", job), 0)
    else:
        parts.append(f"Stuck: {plain(job['reason'], 100)}" + (f" ({plain(job['detail'], 200)})" if job["detail"] else ""))
        parts += ["\n".join(left_over(items))] if left_over(items) else []
        parts.append("I can open it in the browser on your computer and go on from there. Where a page needs you, I wait and you tell me here when it's done.")
        add_button(view, "Open it and fix it with me", STYLE.success, button_id("fill", job), 0)
    add_button(view, "Later", STYLE.secondary, button_id("later", job), 2)
    add_button(view, "I'll send it myself", STYLE.secondary, button_id("byhand", job), 2)
    add_button(view, "Skip this job", STYLE.secondary, button_id("skip", job), 2)
    add_link(view, job, 2)
    embed = discord.Embed(title=plain(job["title"], 200), description="\n\n".join(parts)[:4096], colour=BLUE if number is not None else AMBER if not here else GREEN)
    if waiting:
        embed.set_footer(text=f"{waiting} more waiting after this one")
    return embed, view


WHAT_TO_DO = {
    SIGN_IN: "Sign in there yourself, in the program's window: it is in front now. Signing in in Firefox or your phone doesn't count, the program's browser has its own. "
             "No account yet? Create it there. The window remembers you for a while. **Never send a password here.**",
    NO_FORM: "Go to the page with the application form there (press its Apply button, close what is in the way).",
    BOT_CHECK: "The site checks for bots instead of showing the form, and I don't solve those. **I'll send it myself** gives you the link and what you need, "
               "and the site's other jobs come to you the same way. If you get past it in the program's window, tap Done, go on.",
}


def help_message(job: dict, state: dict) -> tuple[discord.Embed, discord.ui.View]:
    """A page needs you while the form is being filled. The browser window is open on the computer."""
    view, key = discord.ui.View(timeout=None), f"{job['id']}:{state['token']}:0"
    parts = [f"**{plain(state['reason'], 100)}**" + (f": {plain(state['detail'], 400)}" if state["detail"] else "")]
    if state["sent"] and state["reason"] in TRY_AGAIN:
        unsure = state["reason"] == SUBMIT_UNCONFIRMED
        parts.append(("Submit was pressed, but I can't tell whether it went through. Look at the picture, the browser window on your computer, or your email." if unsure
                      else "Submit was pressed, but the site didn't take it. Something on the form is probably missing or wrong.")
                     + "\n\n**Fix it and show me again**: I fill what is missing and show you the form before I press Submit once more. What I can't fill, you can fix in the browser window first."
                     + (" Only tap it when you are sure it was **not** sent." if unsure else ""))
        add_button(view, "It went through", STYLE.success if unsure else STYLE.secondary, f"hanap:sent:{key}", 0)
        add_button(view, "Fix it and show me again", STYLE.secondary if unsure else STYLE.success, f"hanap:go:{key}", 0)
        add_button(view, "It didn't, keep it for later", STYLE.secondary, f"hanap:stop:{key}", 1)
        add_button(view, "It didn't, I'll send it myself", STYLE.secondary, f"hanap:hand:{key}", 1)
        add_button(view, "Skip this job", STYLE.secondary, f"hanap:askdrop:{key}", 1)
    elif state["sent"]:
        parts.append("Submit was pressed, but the site wants something more. Finish it in the browser window on your computer, then tell me how it went.")
        add_button(view, "It went through", STYLE.success, f"hanap:sent:{key}")
        add_button(view, "It didn't, keep it for later", STYLE.secondary, f"hanap:stop:{key}")
        add_button(view, "It didn't, I'll send it myself", STYLE.secondary, f"hanap:hand:{key}")
    else:
        if state["reason"] == SIGN_IN and str(state.get("address", "")).startswith("https://"):
            parts.append(f"The page: {plain(state['address'], 500)}")
        parts.append("The browser window is open on your computer. " + WHAT_TO_DO.get(state["reason"], "Fix this page there. Don't press Submit: I show you the form first."))
        parts.append("Then tap **Done, go on**, and I fill the rest.")
        add_button(view, "Done, go on", STYLE.success, f"hanap:go:{key}")
        add_button(view, "I submitted it myself", STYLE.secondary, f"hanap:sent:{key}")
        add_button(view, "Stop, do it later", STYLE.secondary, f"hanap:stop:{key}")
        add_button(view, "I'll send it myself", STYLE.secondary, f"hanap:hand:{key}")
    parts.append(f"I wait until <t:{int(state['until'])}:t>.")
    return discord.Embed(title=f"I need you: {plain(job['title'], 180)}", description="\n\n".join(parts)[:4096], colour=AMBER), view


def unsure_message(job: dict) -> tuple[discord.Embed, discord.ui.View]:
    """Submit was pressed and the browser is closed, but nobody knows whether it went through. The next job waits for this."""
    view = discord.ui.View(timeout=None)
    add_button(view, "It went through", STYLE.success, f"hanap:went:{job['id']}:x:0")
    add_button(view, "It didn't", STYLE.secondary, f"hanap:wentnot:{job['id']}:x:0")
    add_link(view, job)
    return discord.Embed(title=f"Did it go through? {plain(job['title'], 180)}", colour=AMBER,
                         description=f"**{plain(job['company'], 100)}**\n\nSubmit was pressed, but the site didn't confirm it. Check your email or the site, then tell me. "
                                     "If it didn't go through, you can try again, set it to Later or skip it. The next job comes after this one."), view


def choose_message(job: dict, state: dict) -> tuple[discord.Embed, discord.ui.View]:
    """The form is filled, but which button submits it? The numbers are on the pictures."""
    view, key = discord.ui.View(timeout=None), f"{job['id']}:{state['token']}"
    parts = [f"**I can't tell which button submits the form** ({plain(state['detail'], 200)})."]
    if state["buttons"]:
        parts.append("Tap the one that sends it. Its number is on the pictures. Nothing is pressed yet: I show you the filled form first.")
        parts.append("\n".join(f"**{b['n']}.** {plain(b['text'], 80) or '(no text)'}" + ("" if b["enabled"] else " *(greyed out: something on the form is probably missing)*") for b in state["buttons"]))
    else:
        parts.append("I found no buttons at all on this page.")
    if state["buttons"] and not state["shots"]:
        parts.append("⚠️ The buttons couldn't be pictured.")
    parts.append("Is it only a button to the next page? Press it in the browser window on your computer, then tap **Done, look again**.")
    for b in [b for b in state["buttons"] if b["enabled"]][:20]:
        add_button(view, f"{b['n']}. {b['text'] or '(no text)'}"[:80], STYLE.primary, f"hanap:press:{key}:{b['n']}")
    add_button(view, "Done, look again", STYLE.success, f"hanap:go:{key}:0", 4)
    add_button(view, "I submitted it myself", STYLE.secondary, f"hanap:sent:{key}:0", 4)
    add_button(view, "Stop, do it later", STYLE.secondary, f"hanap:stop:{key}:0", 4)
    parts.append(f"I wait until <t:{int(state['until'])}:t>.")
    return discord.Embed(title=f"Which one is Submit? {plain(job['title'], 180)}", description="\n\n".join(parts)[:4096], colour=AMBER), view


def approval_message(job: dict, state: dict) -> tuple[discord.Embed, discord.ui.View, str]:
    """The filled form, for you to approve: a short list of the answers, the buttons, and the full list as text."""
    full = [f"{job['title']} - {job['company']}", job["link"], ""]
    full += [f"[page {a['page']}] {a['label']}\n    {a['value']}   ({a['source']})" for a in state["answers"]]
    lines = [f"**{plain(job['company'], 100)}** · {plain(job['link'], 200)}"]
    if state.get("button"):
        full.insert(2, f"Submit button you picked: {state['button']}")
        lines.append(f"I press **{plain(state['button'], 80)}**, the button you picked.")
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
    embed = discord.Embed(title=f"Submit this? {plain(job['title'], 180)}", description="\n".join(lines)[:4096], colour=AMBER)
    view = discord.ui.View(timeout=None)
    add_button(view, "Approve and submit", STYLE.success, f"hanap:yes:{job['id']}:{state['token']}:0")
    add_button(view, "Don't submit", STYLE.danger, f"hanap:no:{job['id']}:{state['token']}:0")
    add_button(view, "I'll send it myself", STYLE.secondary, f"hanap:handsend:{job['id']}:{state['token']}:0")
    return embed, view, "\n".join(full)
