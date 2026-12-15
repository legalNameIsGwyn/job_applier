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
from tools import settings as TS

_input = input   # tests replace this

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


def _show(value) -> str:
    return "none" if value is None else str(value)


def ask_choice(question: str, choices, current) -> str | None:
    say()
    say(TS.paint(question, "white", True))
    for number, (word, text) in enumerate(choices, start=1):
        mark = TS.paint("  (now)", "gray") if word == current else ""
        say(f"  {number}. {word.ljust(11)} {text}{mark}")
    while True:
        reply = _input(f"  Pick 1-{len(choices)} (Enter keeps {_show(current)}): ").strip().lower()
        if not reply:
            return None
        words = [w for w, _ in choices]
        if reply in words:
            return reply
        if reply.isdigit() and 1 <= int(reply) <= len(choices):
            return words[int(reply) - 1]
        say(TS.warn(f"  Not one of the choices. Type a number from 1 to {len(choices)} or the word."))


def ask_whole(question: str, current, allow_none: bool = False):
    """A whole number of 1 or more. Returns None to keep the current value, or ("set", value)."""
    say()
    say(TS.paint(question, "white", True))
    while True:
        reply = _input(f"  Number (Enter keeps {_show(current)}): ").strip().lower()
        if not reply:
            return None
        if allow_none and reply in ("none", "no", "0"):
            return ("set", None)
        if reply.isdigit() and int(reply) >= 1:
            return ("set", int(reply))
        say(TS.warn("  A whole number of 1 or more" + (", or none." if allow_none else ".")))


def ask_yesno(question: str, current) -> bool | None:
    say()
    say(TS.paint(question, "white", True))
    while True:
        reply = _input(f"  y/n (Enter keeps {'yes' if current else 'no'}): ").strip().lower()
        if not reply:
            return None
        if reply[0] in "yn":
            return reply[0] == "y"
        say(TS.warn("  Type y or n."))


def confirm_real_submit(word: str) -> bool:
    say()
    say(TS.warn(f"  SUBMIT_MODE = {word!r} means --full-auto will really send applications, with nobody watching."))
    say("  Start with dry-run, read its log for a few runs, and only then switch this on.")
    return _input("  Type YES (capital letters) to turn it on, anything else keeps your current setting: ").strip() == "YES"


def choose_target(profile: str | None, is_global: bool):
    """(profile name or None, is_global). Asks when neither was given on the command line."""
    if profile and is_global:
        TS.fail("Choose one: --profile NAME or --global.")
    if profile or is_global:
        return profile, is_global
    names = PL.list_profiles()
    default = PL.default_name() if PL.default_name() in names else None
    say(TS.paint("Where should the answers be saved?", "white", True))
    say(f"  Profiles: {', '.join(names) or 'none yet'}   (or type: global = the shared defaults for every profile)")
    while True:
        reply = _input(f"  Profile name" + (f" (Enter = {default})" if default else "") + ": ").strip()
        reply = reply or (default or "")
        if reply.lower() == "global":
            return None, True
        if reply in names:
            return reply, False
        say(TS.warn(f"  No profile named '{reply}'."))


def collect(current: dict, target_is_profile: bool) -> dict:
    """Ask every question; returns {setting: new value} for the ones you changed."""
    changes = {}
    for title, questions in TOPICS:
        say()
        say(TS.paint(f"── {title} " + "─" * max(4, 60 - len(title)), "cyan", True))
        for name, question, kind, choices in questions:
            if target_is_profile and name in PL.LOCKED:
                say(TS.paint(f"  ({name} is machine-wide, so a profile can't change it. Use --global.)", "gray"))
                continue
            now = current.get(name)
            if kind == "choice":
                answer = ask_choice(question, choices, now)
                if answer is None or answer == now:
                    continue
                if answer in SUBMIT_REAL and name == "SUBMIT_MODE" and not confirm_real_submit(answer):
                    say(TS.paint(f"  Kept {_show(now)}.", "gray"))
                    continue
                changes[name] = answer
            elif kind in ("whole", "whole_or_none"):
                answer = ask_whole(question, now, allow_none=kind == "whole_or_none")
                if answer is not None and answer[1] != now:
                    changes[name] = answer[1]
            elif kind == "yesno":
                answer = ask_yesno(question, now)
                if answer is not None and answer != now:
                    changes[name] = answer
    return changes


def run(profile: str | None = None, is_global: bool = False) -> int:
    profile, is_global = choose_target(profile, is_global)
    where = "config\\ (every profile)" if is_global else f"profiles\\{profile}\\profile.py"
    say()
    say(TS.paint(f"Setup: how the program runs. Saving to {where}", "white", True))
    say(TS.paint("Enter on any question keeps what is set now. Nothing is written until the end.", "gray"))
    current = TS.values_for_edit(None if is_global else profile)
    if profile and current == TS.effective_values(None):
        say(TS.paint("(This profile has no resume yet, so 'now' shows the shared defaults.)", "gray"))
    changes = collect(current, target_is_profile=not is_global)
    say()
    if not changes:
        say(TS.good("Nothing to change."))
        return 0
    say(TS.paint("You are about to change:", "white", True))
    for name, value in changes.items():
        say(f"  {name.ljust(20)} {TS.short(current.get(name), 20)}  →  {TS.paint(_show(value), 'green', True)}")
    if _input(f"Save these {len(changes)} change(s) to {where}? (y/n): ").strip().lower()[:1] != "y":
        say("Cancelled. Nothing was written.")
        return 1
    failed = 0
    for name, value in changes.items():
        args = argparse.Namespace(name=name, value=_show(value), profile=profile, is_global=is_global, dry_run=False)
        try:
            TS.cmd_set(args)
        except SystemExit as e:   # one setting that can't be written must not stop the rest
            failed += 1
            say(TS.bad(f"  {name}: {e}"))
    say()
    say(TS.good(f"Saved {len(changes) - failed} of {len(changes)}." + (" Restart a running program to use them." if len(changes) > failed else "")))
    return 1 if failed else 0
