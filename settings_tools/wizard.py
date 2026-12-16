"""A few plain questions about how the program RUNS (pace, submitting, freshness, answer review, beeps), then it writes the answers.

    python -m tools.settings wizard                    asks which profile (or global), then the questions
    python -m tools.settings wizard --profile NAME     writes to that profile
    python -m tools.settings wizard --global           writes the shared defaults in config\\

`python -m tools.profile new NAME` offers it right after a profile is created. Every question shows what is set now:
Enter keeps it. Nothing is written until you confirm the summary at the end. Submitting for real (safe-sites or all-sites)
also needs you to type YES. Each answer is saved with the same safe writer as `python -m tools.settings set`.
"""

import argparse

from config import profile_loader as PL
from console.colors import bad, good, paint, warn
from console.prompts import ask_choice, ask_whole, ask_yes_no, value_text
from settings_tools import editor, effective, terminal

SUBMIT_REAL = ("safe-sites", "all-sites")

# (setting, question, kind, choices or None). kind: choice | whole | whole_or_none | yesno
TOPICS = [
    ("How fast, and how much", [
        ("PACING", "How careful should it look when it applies?", "choice",
         [("cautious", "long human-like pauses, the gentlest on your accounts"),
          ("normal", "the usual pauses"),
          ("fast", "short pauses; quicker, but more likely to be rate-limited")]),
        ("APPLY_MAX_PER_RUN", "Most applications to open in one run", "whole", None),
        ("DAILY_APPLY_CAP", "Most applications in one day (none = no cap)", "whole_or_none", None),
    ]),
    ("Submitting", [
        ("SUBMIT_MODE", "What should --full-auto do with a filled form?", "choice",
         [("off", "never submit"),
          ("dry-run", "fill it, then log whether it WOULD have been submitted (a safe way to start)"),
          ("safe-sites", "really submit, on the sites where that is safe (needs YES)"),
          ("all-sites", "really submit on every site it can fill (needs YES)")]),
    ]),
    ("Fresh jobs and open checks", [
        ("STALE_AFTER_DAYS", "A scored job older than this many days gets no documents and no application", "whole", None),
        ("HOURS_OLD", "Only search for jobs posted in the last N hours", "whole", None),
        ("CHECK_IF_OPEN", "How hard should it check that a posting is still open?", "choice",
         [("off", "never check"),
          ("basic", "check LinkedIn and Indeed postings"),
          ("thorough", "also check other sites")]),
    ]),
    ("Answer review and beeps", [
        ("ANSWER_REVIEW", "When the model thinks a filled-in answer is wrong:", "choice",
         [("off", "no review"),
          ("flag", "list it under NEEDS YOUR ATTENTION and change nothing"),
          ("replace", "put the model's suggestion in the field"),
          ("ask", "ask you each time (--full-auto: same as flag)")]),
        ("NOTIFY_BEEP", "Beep when the program is waiting for you? (Windows)", "yesno", None),
    ]),
]


def say(text: str = "") -> None:
    print(text)


def confirm_real_submit(word: str) -> bool:
    say()
    say(warn(f"  SUBMIT_MODE = {word!r} means --full-auto will really send applications, with nobody watching."))
    say("  Start with dry-run, read its log for a few runs, and only then switch this on.")
    return input("  Type YES (capital letters) to turn it on, anything else keeps your current setting: ").strip() == "YES"


def choose_target(profile: str | None, is_global: bool):
    """(profile name or None, is_global). Asks when neither was given on the command line."""
    if profile and is_global:
        terminal.fail("Choose one: --profile NAME or --global.")
    if profile or is_global:
        return profile, is_global
    names = PL.list_profiles()
    default = PL.default_name() if PL.default_name() in names else None
    say(paint("Where should the answers be saved?", "white", True))
    say(f"  Profiles: {', '.join(names) or 'none yet'}   (or type: global = the shared defaults for every profile)")
    while True:
        reply = input(f"  Profile name" + (f" (Enter = {default})" if default else "") + ": ").strip()
        reply = reply or (default or "")
        if reply.lower() == "global":
            return None, True
        if reply in names:
            return reply, False
        say(warn(f"  No profile named '{reply}'."))


def collect(current: dict, target_is_profile: bool) -> dict:
    """Ask every question; returns {setting: new value} for the ones you changed."""
    changes = {}
    for title, questions in TOPICS:
        say()
        say(paint(f"── {title} " + "─" * max(4, 60 - len(title)), "cyan", True))
        for name, question, kind, choices in questions:
            if target_is_profile and name in PL.LOCKED:
                say(paint(f"  ({name} is machine-wide, so a profile can't change it. Use --global.)", "gray"))
                continue
            now = current.get(name)
            if kind == "choice":
                answer = ask_choice(question, choices, now)
                if answer is None or answer == now:
                    continue
                if answer in SUBMIT_REAL and name == "SUBMIT_MODE" and not confirm_real_submit(answer):
                    say(paint(f"  Kept {value_text(now)}.", "gray"))
                    continue
                changes[name] = answer
            elif kind in ("whole", "whole_or_none"):
                answer = ask_whole(question, now, allow_none=kind == "whole_or_none")
                if answer is not None and answer[1] != now:
                    changes[name] = answer[1]
            elif kind == "yesno":
                answer = ask_yes_no(question, now)
                if answer is not None and answer != now:
                    changes[name] = answer
    return changes


def run(profile: str | None = None, is_global: bool = False) -> int:
    profile, is_global = choose_target(profile, is_global)
    where = "config\\ (every profile)" if is_global else f"profiles\\{profile}\\profile.py"
    say()
    say(paint(f"Setup: how the program runs. Saving to {where}", "white", True))
    say(paint("Enter on any question keeps what is set now. Nothing is written until the end.", "gray"))
    current = effective.values_for_edit(None if is_global else profile)
    if profile and current == effective.effective_values(None):
        say(paint("(This profile has no resume yet, so 'now' shows the shared defaults.)", "gray"))
    changes = collect(current, target_is_profile=not is_global)
    say()
    if not changes:
        say(good("Nothing to change."))
        return 0
    say(paint("You are about to change:", "white", True))
    for name, value in changes.items():
        say(f"  {name.ljust(20)} {terminal.short(current.get(name), 20)}  →  {paint(value_text(value), 'green', True)}")
    if input(f"Save these {len(changes)} change(s) to {where}? (y/n): ").strip().lower()[:1] != "y":
        say("Cancelled. Nothing was written.")
        return 1
    failed = 0
    for name, value in changes.items():
        args = argparse.Namespace(name=name, value=value_text(value), profile=profile, is_global=is_global, dry_run=False)
        try:
            editor.cmd_set(args)
        except SystemExit as e:   # one setting that can't be written must not stop the rest
            failed += 1
            say(bad(f"  {name}: {e}"))
    say()
    say(good(f"Saved {len(changes) - failed} of {len(changes)}." + (" Restart a running program to use them." if len(changes) > failed else "")))
    return 1 if failed else 0
