[← README](../README.md)

# Answer parked jobs from your phone (the Discord bot)

A job that needs you is parked with its questions ([Jobs that need you](applying.md#jobs-that-need-you-parked-jobs)). The bot
shows them in a Discord channel of yours, saves your answers, fills the form, and submits it once you approve
it. It runs on your own computer, so the computer has to be on
and the bot running. It never starts a run or fills a form by itself.

```powershell
python -m tools.discord_bot
```

Ctrl-C stops it. Buttons of earlier messages keep working after you start it again.

## Set it up (once)

1. **Make a server for it.** In Discord press `+` > Create My Own, and make a text channel such as `#job-bot`. Make it private:
   what the bot posts is about your applications.
2. **Create the bot.** On <https://discord.com/developers/applications> press New Application and name it. On its **Bot** page
   press Reset Token and copy the token. The bot needs none of the "Privileged Gateway Intents".
3. **Save the token** in `data\discord_token.txt`, and nothing else in that file. Whoever has the token controls the bot:
   never paste it into a chat or the code. If it leaks, press Reset Token again and save the new one.
4. **Invite it.** On the **OAuth2** page, under URL Generator, tick `bot` and `applications.commands`. Then tick the permissions
   View Channels, Send Messages, Embed Links, Attach Files and Read Message History. Open the address it
   gives you and pick your server. In a private channel, also add the bot to the channel (Edit Channel > Permissions).
5. **Copy two IDs.** In Discord's settings turn on Developer Mode (under Advanced). Then right-click your own name > Copy User ID,
   and right-click the channel > Copy Channel ID.
6. **Finish:**

```powershell
pip install -r requirements.txt
python -m tools.discord_bot --setup USER_ID CHANNEL_ID
python -m tools.discord_bot --check
```

`--check` signs in, says what is missing, and posts nothing.

## Who can use it

Only the user you named in `--setup`, and only in that channel. Anyone else is turned away.

## Answering questions

You are asked about **one job at a time**: jobs with questions come first, then newly parked ones, then the best score. Pick an
answer, or tap **Type the answer**. The next question follows. You don't have to do them all: a job you leave alone stays parked.

A picture shows the part of the form around the question, with a red frame around its box. A job that is stuck shows the page it is
stuck on. Jobs that were parked before this was added have no pictures until they are tried again. The pictures can show your other
answers on that page, and they go through Discord like the rest.

- An answer is used the next time that job is filled. A plain question is also remembered for other jobs
  (`data\learned_answers.json`). A required box, a date or an answer the model drafted counts for this job only.
- **Yes** on a required box ticks it for you. **No** leaves it.
- Files, signatures and legal statements can't be answered here.
- **Change an answer** goes back to a question, once all of them are answered.
- **Later** goes on with the next job. `/next` brings back the ones you set to Later.
- **Skip this job** takes it off the parked list for good.
- A job with an open question stays on screen until you are done with it. So does a job you tried to fill: the next one comes only once it is
  submitted, skipped or set to Later. One you haven't tried and that has no question, such as a job that only waits for your **Fill it
  and show me**, makes room when another job has a question, once you haven't touched it for 5 minutes. It goes back in line.
- When the bot starts again, it shows you the current job again.
- A job parked more than `STALE_AFTER_DAYS` (7) days ago is looked up before you are asked about it. If its posting is gone, it is marked
  closed, you get one message about it, and the next job comes. A site that doesn't say so for sure counts as open. Indeed isn't looked up,
  and `CHECK_STILL_OPEN = False` turns this off.
- A job that is stuck without a question has **Open it and fix it with me**: see [When a page needs you](#when-a-page-needs-you).

## Only this run's jobs, or all of them

At first you are asked about every parked job. When an `apply.py --full-auto` run starts, from `/start` or in a terminal, you are asked only
about the jobs that run parks. Once you are through with them the bot says so, with a **Show older jobs** button. The older ones stay parked, and
don't come by themselves.

`/show` changes it at any time, until the next run. `REMOTE_JOBS` in `config\apply_settings.py` changes what a run does:

| `REMOTE_JOBS` | You are asked about |
|---|---|
| `"auto"` (default) | All parked jobs, and only the newest run's once a run starts |
| `"run"` | Always only the newest run's jobs, and you are not offered the older ones |
| `"all"` | Always all parked jobs |

## Draft it for me

A question you type the answer to also has **Draft it for me**. You can add a note, such as "mention my Excel work". The local
model then writes an answer from your resume, the posting and your note. This can take a few minutes.

- **Use it** saves it as your answer, **Edit** lets you change it first, and **Try again** writes a different one, with a new note
  if you like. Nothing is saved until you use it.
- What your note says about you counts as true, so write only true things in it. Anything else that your resume doesn't back is
  taken out (`DRAFT_SELF_CHECK`).
- "No draft" means nothing honest was left, or the model isn't running. A note with the facts helps.

## Filling and approving

When everything is answered, tap **Fill it and show me**. Nothing is filled before that tap. When a page then has a question
it can't answer, **the browser stays open**: you get the question right away, and **Go on with the form** fills the rest of that same page
and continues. It waits `REMOTE_HELP_MINUTES` (30) after your last answer, then the job stays parked with its questions. The form is filled
again with your answers in a terminal window of its own, where you can watch it, and you get pictures of it
and the full list of answers as `answers.txt`. The message above it has the resume and cover letter that were attached, as the files the site got
and as text you can read in Discord.

> **Approve and submit really sends the application**, also when `SUBMIT_MODE` is `"dry-run"` or `"off"`. Those settings are
> for `--full-auto` runs, where nobody looks at the form. Here you decide about one form.

- A tap counts only for the very form it was shown under. **Don't submit**, or no answer within `REMOTE_APPROVAL_MINUTES` (15),
  means nothing is sent and the job stays parked.
- Drafts and remarks of the answer review are listed under "Look at these". Read them before you approve.
- Afterwards the bot says what the site answered. Where it didn't go through, or the page didn't say so, you
  are asked what to do: see [When Submit didn't work](#when-submit-didnt-work).
- **Stop** under the message, `/stop`, or Ctrl-C in that window ends it at once.
- Forms are filled one at a time, and never while `apply.py` is running: both need the browser.

## When a page needs you

A missing Apply button or a field it can't fill doesn't end the try. The bot sends a picture of the page and waits up
to `REMOTE_HELP_MINUTES` (30); without an answer the job stays parked. Fix the page in the browser window on your computer, then tap:

| Button | What happens |
|---|---|
| **Done, go on** | It fills the rest, from the page that is open now |
| **I submitted it myself** | The job is recorded as applied |
| **Stop, do it later** | The job stays parked |

Don't press Submit there yourself unless you want to send it: the bot shows you the filled form first.
Sometimes a site asks for a code or a bot check after Submit. Finish that in the browser, then tap **It went through** or
**It didn't, keep it for later**. Passwords, codes and bot checks are always yours to do, on the computer. Never send a password in Discord.
A job that needs a sign-in isn't opened (one that turns out to need it is set aside). When no other job is left, or after `/show sign-in jobs`,
you get its links, documents and answers to copy, and you apply yourself. See [Jobs that need a sign-in](applying.md#jobs-that-need-a-sign-in).

## Sending it yourself

Where a site stops bots, tap **I'll send it myself**: under a job, on an "I need you" message (also after a bot check after Submit),
or under the filled form instead of approving it. Nothing is submitted, the window closes, and you get the links, the resume and cover letter
and the answers to copy, like for a [job that needs a sign-in](applying.md#jobs-that-need-a-sign-in). Then tap **I applied**. That job is
never opened by the program again.

The site is remembered too: once it showed a bot check, or you sent one of its jobs yourself, its other jobs come to you this way
without being opened, after all the others. The card says so (🤖). `python -m tools.signin clear SITE` lets the program try that site again.

## When Submit didn't work

When the site shows an error after Submit (a required field was blank, for example), or nothing says the application was received, you get a
picture of the page and the browser stays open:

| Button | What happens |
|---|---|
| **Fix it and show me again** | It fills what is missing and shows you the form. Submit is pressed again only after you approve it again |
| **It went through** | The job is recorded as applied |
| **It didn't, keep it for later** | The job stays parked, and the next one comes |
| **Skip this job** | It asks once more, then takes the job off the list for good |

Without a confirmation, check your email before you tap **Fix it and show me again**, so you don't apply twice. If you don't answer in
`REMOTE_HELP_MINUTES`, the browser closes and the bot asks **Did it go through?** The next job waits for your answer. `/next` goes on without it.

## When it can't tell which button is Submit

You get pictures of the page with a number on every button. Tap the one that sends the application. Nothing is pressed yet: you
see the filled form first, with the name of the button you picked, and it is pressed only after you approve.

- A greyed-out button can't be picked. Something on the form is probably still missing.
- Is it only a button to the next page? Press it in the browser on your computer, then tap **Done, look again**.
- If the button changes after you picked it, you are asked again.

## Indeed's own jobs: `/indeed`

Some Indeed jobs have no employer's link: you can only apply on Indeed, which doesn't let a program in. You apply to those yourself,
on your phone or in your own browser, and the bot does the rest. It never opens Indeed.

`/indeed` takes a profile, and `jobs` (the most to prepare, 10 if you leave it out). It picks the same jobs a run would: at least `MIN_SCORE`,
scored in the last `STALE_AFTER_DAYS` days, and not handled yet. A terminal window makes the documents, one job ahead of you.
You get one job at a time, best score first: its resume and cover letter, the link, and answers to the usual questions to copy.
Those come only from your rules and saved answers (`config\answers.py`); the list of questions is `USUAL` in `remote\indeed_jobs.py`.
Apply, check everything, send it, then tap:

| Button | What happens |
|---|---|
| **I applied** | Recorded as applied and tracked |
| **Later** | Nothing is recorded. The next `/indeed` offers it again |
| **It's closed** | Recorded as closed |
| **It's on the employer's site** | You paste that link, and a normal run can fill the job |
| **Skip this job** | It asks once more, then takes the job off the list for good |
| **Stop for now** | Ends `/indeed`, like `/stop` |

The bot can't see whether you really applied: it believes your tap. Parked jobs wait until you are through. `/next` shows the job again.
The buttons keep working after the window is closed. The sheet is updated as you go, or when the run that is going ends.

## Starting and stopping a run

`/start` runs `apply.py --full-auto`, with the profile you pick. `jobs` is the most it opens per round. With `scrape` on it also looks
for new jobs and repeats until you stop it; with `scrape` off it ends once the jobs it has are done. A run follows `SUBMIT_MODE`,
and jobs that need you come to the channel. The run has a terminal window of its
own. **Stop the run** or `/stop` lets it finish the job it is on; **Stop right now** or Ctrl-C in the window ends it at once.

## Commands

| In Discord | What it does |
|---|---|
| `/next` | Shows the current job again, or brings back the ones you set to Later |
| `/show` | `this run` or `all jobs`: which jobs you are asked about, until the next run |
| `/parked` | Every parked job, and what it waits for |
| `/indeed` | Goes through Indeed's own jobs: you apply, it prepares the documents and keeps track |
| `/start` | Starts a run |
| `/stop` | Stops the form being filled at once. Otherwise the run finishes the job it is on, then ends |
| `/status` | What is running, today's counts, which jobs you are asked about, and whether runs may submit |

## If something is wrong

- **The sheet isn't updated, or `/indeed` says openpyxl isn't installed:** run `python -m pip install -r requirements.txt` with the Python that runs the bot.
- **It says the token is refused:** reset it in the Developer Portal and save the new one.
- **It can't open the channel, or isn't allowed to post:** add the bot to the private channel and check its permissions there.
- **"That message is out of date":** the job was tried again since. Use the newest message, or `/next`.

## Its files

All of them are in `data\`, which stays out of git: `discord_token.txt`, `discord.json` (the two IDs) and `discord_messages.json`
(which message shows which job), and `last_run.json` (when the newest run started). `question_pictures\` holds the pictures of parked
jobs, until a job is done or skipped. `remote\` holds the pictures of each job's last try, with your answers in them,
`remote\indeed\` and `discord_indeed.json` hold where `/indeed` is, and `windows\` the notes between the bot and its terminal windows.
