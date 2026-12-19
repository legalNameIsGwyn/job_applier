[← README](../README.md)

# Answer parked jobs from your phone (the Discord bot)

A job that needs you is parked with its questions ([Jobs that need you](applying.md#jobs-that-need-you-parked-jobs)). The bot
shows them in a Discord channel of yours and saves your answers. It runs on your own computer, so the computer has to be on
and the bot running.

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
   View Channels, Send Messages, Embed Links and Read Message History. Open the address it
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

Each job that parked with questions is posted once. Pick an answer, or tap **Type the answer**.

- An answer is used the next time that job is filled. A plain question is also remembered for other jobs
  (`data\learned_answers.json`). A required box, a date or an answer the model drafted counts for this job only.
- **Yes** on a required box ticks it for you. **No** leaves it.
- Files, signatures and legal statements can't be answered here.
- **Skip this job** takes it off the parked list for good.

## What it can't do

It never opens a form and never submits anything. It only saves answers.

## Commands

`/parked` lists every parked job and what it waits for.

## If something is wrong

- **It says the token is refused:** reset it in the Developer Portal and save the new one.
- **It can't open the channel, or isn't allowed to post:** add the bot to the private channel and check its permissions there.
- **"That message is out of date":** the job was tried again since. Use the newest message.

## Its files

All of them are in `data\`, which stays out of git: `discord_token.txt`, `discord.json` (the two IDs) and `discord_messages.json`
(which message shows which job).
