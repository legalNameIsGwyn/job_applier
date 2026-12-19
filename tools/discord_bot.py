"""Answer parked jobs from your phone, through your own Discord bot. It runs on this computer until you press Ctrl-C.

    python -m tools.discord_bot                                run it: jobs that need you, your answers, approving
    python -m tools.discord_bot --setup USER_ID CHANNEL_ID     who may use it, and the channel it posts in
    python -m tools.discord_bot --check                        sign in, check the channel, stop (posts nothing)

It only listens to that one person in that one channel. It fills a form again when you ask, shows it to you, and submits it only
after you tap Approve under it.
The token is read from data\\discord_token.txt and is never printed or logged.
"""

import argparse
import os

from db.active_profile import select_profile
from remote import settings
from runtime import run_lock, run_log
from runtime.process_info import process_start

PID_FILE = "discord_bot.json"   # not a *.lock file: the bot may run next to apply.py


def main() -> None:
    parser = argparse.ArgumentParser(description="The Discord bot for parked jobs.")
    parser.add_argument("--profile", help="profile to load the settings of (the bot shows the parked jobs of every profile)")
    parser.add_argument("--setup", nargs=2, type=int, metavar=("USER_ID", "CHANNEL_ID"), help="who may use the bot, and where it posts")
    parser.add_argument("--check", action="store_true", help="sign in, check the channel and stop")
    args = parser.parse_args()
    if args.setup:
        settings.write("discord.json", {"user_id": args.setup[0], "channel_id": args.setup[1]})
        print(f"[DISCORD] Saved to {settings.DATA / 'discord.json'}.")
        return
    owner, channel = settings.who_and_where()
    token = settings.token()
    try:
        from remote.discord_app import run
    except ModuleNotFoundError as e:
        if (e.name or "").split(".")[0] != "discord":
            raise
        raise SystemExit("[DISCORD] The library isn't installed. Run:  python -m pip install discord.py") from None
    if not args.check:
        other = settings.read(PID_FILE)
        if other and run_lock.still_running(other):
            raise SystemExit(f"[DISCORD] The bot is already running (process {other['pid']}).")
        settings.write(PID_FILE, {"pid": os.getpid(), "process_started": process_start(os.getpid())})
        select_profile(args.profile)
        run_log.start("discord bot")
    problem = run(owner, channel, token, check_only=args.check)
    if problem:
        raise SystemExit(f"[DISCORD] Not working: {problem}")


if __name__ == "__main__":
    main()
