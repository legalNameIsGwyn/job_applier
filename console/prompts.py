"""Asking the person at the keyboard. Every command-line question goes through here.

    confirm              one y/N question, "no" unless you type y
    confirm_word         a dangerous step: you type a whole word to go on
    ask_text             free text, with a default and a check
    pick_number          one option from a numbered list
    confirm_with_default a y/n question where Enter takes the default
    ask_choice, ask_whole, ask_yes_no    change a setting: Enter keeps what is set now (None = keep)

Questions asked in the middle of a run are in runtime/ask.py.
"""

from console.colors import paint, warn


def confirm(question: str) -> bool:
    """'question [y/N] ': True only for y or yes."""
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def confirm_word(what: str, word: str) -> bool:
    return input(f"{what}\nAre you sure? Type {word} to continue: ").strip() == word


def ask_text(prompt: str, default=None, required: bool = False, validate=None) -> str:
    shown = "" if default is None or default == "" else f" [{default}]"
    while True:
        try:
            raw = input(f"{paint('›', 'magenta', True)} {prompt}{paint(shown, 'gray')}: ").strip()
        except (EOFError, KeyboardInterrupt):
            raise SystemExit("\nCancelled. Nothing was written.")
        if not raw and shown:
            raw = str(default)
        if not raw and required:
            print(paint("  Please enter a value.", "red"))
            continue
        error = validate(raw) if validate and raw else None
        if error:
            print(paint(f"  {error}", "red"))
            continue
        return raw


def pick_number(prompt: str, options: list[tuple[str, str]], default: int = 1) -> int:
    for i, (label, hint) in enumerate(options, start=1):
        print(f"  {paint(i, 'cyan', True)}) {label}" + (paint(f"   {hint}", "gray") if hint else ""))
    check = lambda r: None if r.isdigit() and 1 <= int(r) <= len(options) else f"Enter a number from 1 to {len(options)}."
    return int(ask_text(prompt, default, validate=check))


def confirm_with_default(prompt: str, default: bool = True) -> bool:
    raw = ask_text(prompt + (" (Y/n)" if default else " (y/N)"),
              validate=lambda r: None if r.lower() in ("y", "yes", "n", "no") else "Type y or n.")
    return default if not raw else raw.lower().startswith("y")


# ---- questions about a setting that already has a value


def value_text(value) -> str:
    return "none" if value is None else str(value)


def ask_choice(question: str, choices, current) -> str | None:
    print()
    print(paint(question, "white", True))
    for number, (word, text) in enumerate(choices, start=1):
        mark = paint("  (now)", "gray") if word == current else ""
        print(f"  {number}. {word.ljust(11)} {text}{mark}")
    while True:
        reply = input(f"  Pick 1-{len(choices)} (Enter keeps {value_text(current)}): ").strip().lower()
        if not reply:
            return None
        words = [w for w, _ in choices]
        if reply in words:
            return reply
        if reply.isdigit() and 1 <= int(reply) <= len(choices):
            return words[int(reply) - 1]
        print(warn(f"  Not one of the choices. Type a number from 1 to {len(choices)} or the word."))


def ask_whole(question: str, current, allow_none: bool = False):
    """A whole number of 1 or more. Returns None to keep the current value, or ("set", value)."""
    print()
    print(paint(question, "white", True))
    while True:
        reply = input(f"  Number (Enter keeps {value_text(current)}): ").strip().lower()
        if not reply:
            return None
        if allow_none and reply in ("none", "no", "0"):
            return ("set", None)
        if reply.isdigit() and int(reply) >= 1:
            return ("set", int(reply))
        print(warn("  A whole number of 1 or more" + (", or none." if allow_none else ".")))


def ask_yes_no(question: str, current) -> bool | None:
    print()
    print(paint(question, "white", True))
    while True:
        reply = input(f"  y/n (Enter keeps {'yes' if current else 'no'}): ").strip().lower()
        if not reply:
            return None
        if reply[0] in "yn":
            return reply[0] == "y"
        print(warn("  Type y or n."))
