"""See and change settings without digging through the config files.

    python -m tools.settings                               the everyday settings, with their values and where each comes from
    python -m tools.settings show [--profile NAME] [--all] the same; --all lists every setting, grouped by file
    python -m tools.settings explain NAME                  what a setting does, its default, who can change it, what reads it
    python -m tools.settings set NAME VALUE --profile P    change a setting for ONE profile (writes profiles\\P\\profile.py)
    python -m tools.settings set NAME VALUE --global       change the shared default (writes config\\*.py), for every profile
    python -m tools.settings wizard [--profile P|--global] answer a few questions; it sets pace, submitting, freshness and answer review
    python -m tools.settings why "Job title" [--company X] [--text "posting text"]   why a job would be skipped

VALUE is a Python value: 6, true, none, "text", ["a", "b"], (8, 20). Plain words count as text:
    python -m tools.settings set LOCATION "Norfolk, VA" --global
    python -m tools.settings set PACING cautious --profile software
    python -m tools.settings set SEARCH_TERMS '["python developer", "data analyst"]' --profile software
Add --dry-run to see the change without writing it. A running program needs a restart to see a changed setting.

Which value wins: a command-line flag, then the profile, then an environment variable (OLLAMA_MODEL, JOBS_DB), then config\\.
"""

import os
import sys

_COMMAND = next((a for a in sys.argv[1:] if not a.startswith("-")), "")
if _COMMAND != "why":   # "why" uses the profile's real rules; everything else works on files and defaults
    os.environ["JOB_PROFILE"] = "_defaults"

import argparse
import ast
import difflib
import importlib
import io
import json
import re
import subprocess
import tokenize
from dataclasses import dataclass, field
from pathlib import Path

from config import profile_loader as PL

MAIN_FILES = ["settings", "apply_settings", "filter_rules"]   # the files with an EVERYDAY section
PRESET_WORDS = {}   # filled from config/presets.py when needed

# ------------------------------------------------------------------------------------ appearance
if os.name == "nt":
    os.system("")   # switches ANSI colors on in older Windows consoles
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass
_COLOR = sys.stdout.isatty()
_CODES = {"magenta": "95", "green": "92", "yellow": "93", "red": "91", "cyan": "96", "gray": "90", "white": "97"}


def paint(text, color: str, bold: bool = False) -> str:
    return f"\033[{'1;' if bold else ''}{_CODES[color]}m{text}\033[0m" if _COLOR else str(text)


def good(text: str) -> str:
    return paint("✔ ", "green", True) + text


def bad(text: str) -> str:
    return paint("✖ ", "red", True) + text


def warn(text: str) -> str:
    return paint("! ", "yellow", True) + text


def fail(text: str) -> None:
    print(bad(text))
    raise SystemExit(1)


def short(value, width: int = 46) -> str:
    text = " ".join(repr(value).split())
    return text if len(text) <= width else text[: width - 1] + "…"


# ------------------------------------------------------------------------------------ reading the config files
@dataclass
class Info:
    name: str
    stem: str                    # "settings", "apply_settings", ...
    line: int                    # first line of the assignment
    end_line: int
    value_start: tuple           # (line, byte column) of the value
    value_end: tuple
    doc: list = field(default_factory=list)   # comment lines right above it
    inline: str = ""             # comment at the end of its last line
    section: str = ""            # the "# ---- topic" heading above it
    everyday: bool = False
    literal: bool = True         # the value is a plain Python literal (not os.environ.get(...), a path...)
    raw: object = None           # that literal (None when it is not one, or when the file says None)


_BANNER = re.compile(r"^#\s*(?:-{3,}|={3,})\s*(.*?)\s*(?:-+|=+)?\s*$")


def read_config(stem: str) -> dict:
    """{NAME: Info} for every setting in config/<stem>.py, found by reading the file (nothing is imported)."""
    path = PL.CONFIG_DIR / f"{stem}.py"
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    comments = {}
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type == tokenize.COMMENT:
            comments[tok.start[0]] = tok.string.lstrip("#").strip()
    everyday_from = next((i for i, l in enumerate(lines, 1) if l.startswith("# EVERYDAY SETTINGS")), None)
    advanced_from = next((i for i, l in enumerate(lines, 1) if l.startswith("# ADVANCED")), None)
    found = {}
    for node in ast.parse(text).body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id.isupper()):
            continue
        doc, i = [], node.lineno - 2
        while i >= 0 and lines[i].lstrip().startswith("#") and not _BANNER.match(lines[i].strip()):
            doc.append(lines[i].lstrip("# ").rstrip())
            i -= 1
        section = ""
        for j in range(node.lineno - 2, -1, -1):
            m = _BANNER.match(lines[j].strip())
            if m and m.group(1) and not m.group(1).startswith(("EVERYDAY", "ADVANCED")):
                section = m.group(1)
                break
        try:
            raw, literal = ast.literal_eval(node.value), True
        except ValueError:
            raw, literal = None, False
        found[node.targets[0].id] = Info(
            name=node.targets[0].id, stem=stem, line=node.lineno, end_line=node.end_lineno,
            value_start=(node.value.lineno, node.value.col_offset), value_end=(node.value.end_lineno, node.value.end_col_offset),
            doc=list(reversed(doc)), inline=comments.get(node.end_lineno, ""), section=section,
            everyday=bool(everyday_from and node.lineno > everyday_from and (advanced_from is None or node.lineno < advanced_from)),
            literal=literal, raw=raw)
    return found


def all_settings() -> dict:
    """{NAME: Info} across every config file that holds settings."""
    found = {}
    for stem in sorted(set(PL.known_names().values())):
        for name, info in read_config(stem).items():
            found.setdefault(name, info)
    return found


def default_value(name: str, stem: str):
    return getattr(importlib.import_module(f"config.{stem}"), name, None)


def preset_groups() -> dict:
    from config import presets
    return presets._GROUPS


def preset_of(name: str):
    """The preset (PACING, SUBMIT_MODE, CHECK_IF_OPEN) that fills this setting in, or None."""
    for group, table in preset_groups().items():
        if any(name in row for row in table.values()):
            return group
    return None


# ------------------------------------------------------------------------------------ effective values of a profile
def effective_values(profile: str | None) -> dict:
    """{NAME: value} as the programs will see them for this profile. Runs the real config loader in a child
    process, so presets, renamed settings and overrides all resolve exactly as they do in a normal run."""
    if not profile or profile == PL.DEFAULTS:
        return {n: default_value(n, stem) for n, stem in PL.known_names().items()}
    code = ("import json, importlib, sys\nfrom config import profile_loader as PL\nout = {}\n"
            "for name, stem in PL.known_names().items():\n"
            "    out[name] = repr(getattr(importlib.import_module('config.' + stem), name, None))\n"
            "print('@@' + json.dumps(out))\n")
    env = {k: v for k, v in os.environ.items() if k != "JOB_PROFILE"}
    done = subprocess.run([sys.executable, "-c", code, "--profile", profile], cwd=PL.PROJECT_DIR, env=env,
                          capture_output=True, text=True)
    marker = next((l for l in done.stdout.splitlines() if l.startswith("@@")), None)
    if done.returncode or marker is None:
        fail((done.stderr or done.stdout).strip().splitlines()[-1] if (done.stderr or done.stdout).strip() else
             f"could not load profile {profile}")
    return {k: ast_or_text(v) for k, v in json.loads(marker[2:]).items()}


def ast_or_text(text: str):
    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return text   # a path or other object: shown as text


def resolve_profile(name: str | None):
    """(name, Resolved or None). None = the default profile; a missing profile falls back to defaults with a note."""
    name = name or PL.default_name()
    if name == PL.DEFAULTS:
        return PL.DEFAULTS, None
    try:
        return name, PL.resolve(name)
    except PL.ProfileError as e:
        print(warn(f"{e}  Showing the shared defaults instead."))
        return PL.DEFAULTS, None


def source_of(name: str, res, info: Info) -> str:
    if name in PL.LOCKED:
        return "machine-wide"
    if res is not None and name in res.overrides:
        owner = res.origins[name]
        return f"profile {owner}" if owner == res.name else f"from {owner}"
    group = preset_of(name)
    if group and info.literal and info.raw is None:
        return f"preset {group}"
    return "default"


# ------------------------------------------------------------------------------------ show
def cmd_show(args) -> None:
    name, res = resolve_profile(args.profile)
    values = effective_values(name)
    infos = all_settings()
    print(paint(f"Settings  ·  profile {name}", "white", True))
    stems = MAIN_FILES if not args.all else sorted(set(PL.known_names().values()), key=lambda s: (s not in MAIN_FILES, s))
    for stem in stems:
        rows = [i for i in read_config(stem).values() if args.all or i.everyday]
        if not rows:
            continue
        print()
        print(paint(f"config\\{stem}.py" + ("" if args.all else "  (everyday)"), "cyan", True))
        last = None
        for info in sorted(rows, key=lambda i: i.line):
            if args.all and stem in MAIN_FILES and info.everyday != last:
                last = info.everyday
                print(paint("  EVERYDAY" if last else "  ADVANCED", "gray"))
            src = source_of(info.name, res, info)
            colour = "magenta" if src.startswith(("profile", "from")) else "gray"
            print(f"  {info.name:<30}{short(values.get(info.name)):<48}{paint(src, colour)}")
    changed = [n for n in (res.overrides if res else {}) if n in infos and (args.all or not infos[n].everyday)]
    if changed and not args.all:
        print()
        print(paint(f"{len(changed)} more setting(s) differ in this profile: ", "white", True) + ", ".join(sorted(changed)))
    print()
    where = "--global" if name == PL.DEFAULTS else f"--profile {name}   (or --global)"
    print(paint(f"  Change one: python -m tools.settings set NAME VALUE {where}   ·   explain one: python -m tools.settings explain NAME", "gray"))


# ------------------------------------------------------------------------------------ explain
def code_users(name: str) -> list:
    pattern = re.compile(rf"\b{name}\b")
    users = []
    for path in sorted(PL.PROJECT_DIR.rglob("*.py")):
        rel = path.relative_to(PL.PROJECT_DIR)
        if rel.parts[0] in ("config", "profiles", ".git", "venv", ".venv") or "site-packages" in rel.parts or rel == Path("tools/settings.py"):
            continue
        try:
            if pattern.search(path.read_text(encoding="utf-8")):
                users.append(str(rel).replace("/", "\\"))
        except (OSError, UnicodeDecodeError):
            continue
    return users


def canonical(name: str) -> str:
    """Upper-case the name, follow a rename, and say so; exit with suggestions if it isn't a setting."""
    name = name.strip().upper()
    if name in PL.RENAMED:
        target = PL.RENAMED[name]
        target = target if isinstance(target, str) else target[0]
        print(warn(f"{name} is now called {target}."))
        name = target
    if name not in PL.known_names():
        close = difflib.get_close_matches(name, list(PL.known_names()), n=3)
        fail(f"{name} isn't a setting." + (f" Did you mean {', '.join(close)}?" if close else "")
             + "  List them all: python -m tools.settings show --all")
    return name


def cmd_explain(args) -> None:
    name = canonical(args.name)
    stem = PL.known_names()[name]
    info = read_config(stem)[name]
    value = default_value(name, stem)
    print(paint(name, "white", True) + paint(f"   config\\{stem}.py, line {info.line}", "gray"))
    where = ("EVERYDAY" if info.everyday else "ADVANCED") + (f": {info.section}" if info.section else "")
    print(paint(f"  section   {where}", "gray"))
    print()
    text = [*info.doc, info.inline] if info.inline else list(info.doc)
    for line in text or ["(no description in the file)"]:
        print("  " + line)
    print()
    group = preset_of(name)
    follows = bool(group) and name not in preset_groups() and info.literal and info.raw is None
    print(f"  {paint('default', 'cyan')}     {short(value, 90)}" + (f"   (None in the file: filled in from {group})" if follows else ""))
    if group and name not in preset_groups():
        print(f"  {paint('preset', 'cyan')}      {'follows ' + group + ' while it is None' if follows else 'part of ' + group + ' (you set it, so it wins)'}: see config\\presets.py")
    if name in preset_groups():
        table = preset_groups()[name]
        print(f"  {paint('words', 'cyan')}       {', '.join(table)}   (what each means: config\\presets.py)")
    if name in PL.LOCKED:
        print(f"  {paint('who', 'cyan')}         machine-wide: a profile can't change it. Use --global.")
    else:
        print(f"  {paint('who', 'cyan')}         a profile can change it (profiles\\NAME\\profile.py), or --global for everyone")
    sets = []
    for profile in PL.list_profiles(include_templates=False):
        try:
            res = PL.resolve(profile)
        except PL.ProfileError:
            continue
        if name in res.overrides and res.origins[name] == profile:
            sets.append(f"{profile} = {short(res.overrides[name], 30)}")
    print(f"  {paint('profiles', 'cyan')}    " + (", ".join(sets) if sets else "none set it (all use the default)"))
    users = code_users(name)
    print(f"  {paint('read by', 'cyan')}     " + (", ".join(users[:8]) + (f" and {len(users) - 8} more" if len(users) > 8 else "") if users else "no code outside config\\ reads it directly"))
    print()
    print(paint(f"  Change it: python -m tools.settings set {name} VALUE --profile NAME   (or --global)", "gray"))


# ------------------------------------------------------------------------------------ set
def parse_value(text: str, expected):
    low = text.strip().lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("none", "null"):
        return None
    try:
        value = ast.literal_eval(text)
    except (ValueError, SyntaxError):
        value = text
    if isinstance(expected, str) and not isinstance(value, str):
        return text   # a text setting: 2024 means the text "2024"
    return value


def check_value(name: str, value, current):
    """(value, error). Converts a list to a tuple where the setting is a tuple; checks the type."""
    group_table = preset_groups().get(name)
    if group_table is not None:
        if str(value).strip().lower() not in group_table:
            return value, f"{name} must be one of: {', '.join(group_table)}"
        return str(value).strip().lower(), None
    if current is None or value is None:
        return value, None
    if isinstance(current, bool):
        return (value, None) if isinstance(value, bool) else (value, f"{name} is on/off: use true or false")
    if isinstance(current, (int, float)):
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        return (value, None) if ok else (value, f"{name} is a number")
    if isinstance(current, str):
        return (value, None) if isinstance(value, str) else (value, f"{name} is text: put it in quotes")
    if isinstance(current, tuple):
        if isinstance(value, (list, tuple)):
            return tuple(value), None
        return value, f"{name} is a pair or list of values, like (8, 20)"
    if isinstance(current, list):
        return (list(value), None) if isinstance(value, (list, tuple)) else (value, f"{name} is a list, like [\"a\", \"b\"]")
    if isinstance(current, dict):
        return (value, None) if isinstance(value, dict) else (value, f"{name} is a dictionary, like {{\"a\": 1}}")
    return value, f"{name} is a file location or other computed value: edit it by hand in config\\"


def literal(value, indent: str = "", width: int = 96) -> str:
    """A Python literal for value, wrapped one item per line when it is long."""
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple, dict)):
        if isinstance(value, dict):
            items = [f"{literal(k)}: {literal(v)}" for k, v in value.items()]
            open_, close = "{", "}"
        else:
            items = [literal(v) for v in value]
            open_, close = ("[", "]") if isinstance(value, list) else ("(", ")")
        flat = open_ + ", ".join(items) + ("," if isinstance(value, tuple) and len(items) == 1 else "") + close
        if len(flat) + len(indent) <= width:
            return flat
        return open_ + "\n" + "".join(f"{indent}    {item},\n" for item in items) + indent + close
    return repr(value)


def _offset(lines: list, line: int, byte_col: int) -> int:
    return sum(len(l) for l in lines[: line - 1]) + len(lines[line - 1].encode("utf-8")[:byte_col].decode("utf-8"))


def replace_value(text: str, node_value, new_text: str) -> str:
    lines = text.splitlines(keepends=True)
    a = _offset(lines, node_value.lineno, node_value.col_offset)
    b = _offset(lines, node_value.end_lineno, node_value.end_col_offset)
    return text[:a] + new_text + text[b:]


def edit_assignment(text: str, name: str, new_value, expect_literal_note: list):
    """Replace the value of NAME = ... in text. Returns the new text, or None if it isn't assigned there."""
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id == name:
            try:
                ast.literal_eval(node.value)
            except ValueError:
                expect_literal_note.append(ast.unparse(node.value))
            return replace_value(text, node.value, literal(new_value))
    return None


def cmd_set(args) -> None:
    name = canonical(args.name)
    stem = PL.known_names()[name]
    current = default_value(name, stem)
    value = parse_value(args.value, current)
    value, error = check_value(name, value, current)
    if error:
        fail(error)
    if bool(args.profile) == bool(args.is_global):
        fail("Say where to change it: --profile NAME (one profile) or --global (the shared default).")
    note = []
    if args.is_global:
        path = PL.CONFIG_DIR / f"{stem}.py"
        old_text = path.read_text(encoding="utf-8")
        new_text = edit_assignment(old_text, name, value, note)
        label = f"config\\{stem}.py"
        if new_text is None:
            fail(f"Couldn't find {name} in {label}.")
    else:
        if name in PL.LOCKED:
            fail(f"{name} is machine-wide: a profile can't change it. Use --global instead.")
        if not PL.profile_file(args.profile).is_file():
            fail(f"No profile named '{args.profile}'. Existing profiles: {', '.join(PL.list_profiles()) or 'none yet'}.")
        path = PL.profile_file(args.profile)
        old_text = path.read_text(encoding="utf-8")
        label = f"profiles\\{args.profile}\\profile.py"
        new_text = edit_assignment(old_text, name, value, note)
        if new_text is None:
            template = re.compile(rf"^#\s*{name}\s*=.*$", re.M)
            if template.search(old_text):
                new_text = template.sub(lambda m: f"{name} = {literal(value)}", old_text, count=1)
            else:
                new_text = old_text + ("" if old_text.endswith("\n") or not old_text else "\n") + f"{name} = {literal(value)}\n"
    try:
        ast.parse(new_text)
    except SyntaxError as e:
        fail(f"That would leave {label} with a syntax error ({e.msg}); nothing was changed.")
    old = current if args.is_global else values_for_edit(args.profile).get(name)
    shown_old = short(old, 60)
    print(f"  {paint(name, 'white', True)}   {label}")
    print(f"  {shown_old}  →  {paint(short(value, 60), 'green', True)}")
    for expr in note:
        print(warn(f"this replaces the expression {expr}, so any environment variable it read no longer applies."))
    if args.dry_run:
        print(paint("  --dry-run: nothing was written.", "gray"))
        return
    path.write_text(new_text, encoding="utf-8")
    print(good(f"saved to {label}. Restart a running program to use it."))
    if not args.is_global and args.profile:
        print(paint(f"  Check the profile: python -m tools.profile check {args.profile}", "gray"))


# ------------------------------------------------------------------------------------ why
def cmd_why(args) -> None:
    from core.filters import filter_reason
    res = PL.active()
    profile = res.name if res else PL.DEFAULTS
    origins = res.origins if res else {}

    def setting(name: str) -> str:
        who = origins.get(name)
        return f"{name} ({'profile ' + who if who else 'config\\filter_rules.py'})"

    print(paint(f"Rules for profile {profile}", "white", True) + paint(f"   title: {args.title!r}   company: {args.company!r}", "gray"))
    stages = [("Stage 1 (before the description is fetched)", [
        (filter_reason(args.title, ""), None), (filter_reason("", args.company), None)])]
    blocked = False
    names = {"blocked title": "BLOCKED_TITLE_WORDS", "higher-level title": "LEVEL_SUFFIX_PATTERN", "blocked company": "BLOCKED_COMPANIES"}
    for label, results in stages:
        hits = [r for r, _ in results if r]
        for reason in hits:
            blocked = True
            key = next((n for k, n in names.items() if k in reason), None)
            print(bad(f"{label}: {reason.replace('Filtered: ', '')}") + (paint(f"   ← {setting(key)}", "yellow") if key else ""))
        if not hits:
            print(good(f"{label}: nothing blocks it"))
    if args.text:
        reason = filter_reason("", "", args.text)
        if reason:
            blocked = True
            print(bad("Stage 2 (after the description): " + reason.replace("Filtered: ", "")) + paint(f"   ← {setting('MAX_MIN_YEARS')}", "yellow"))
        else:
            print(good("Stage 2 (after the description): the years of experience asked are allowed"))
        try:
            from core.scorer import blocked_reason
        except ImportError as e:
            print(warn(f"Stage 3 (clearance / citizenship) needs the {e.name} package, which isn't installed here: skipped."))
        else:
            reason = blocked_reason(args.title, args.text)
            if reason:
                blocked = True
                print(bad("Stage 3 (while scoring): " + reason) + paint(f"   ← {setting('BLOCKER_PATTERNS')}", "yellow"))
            else:
                print(good("Stage 3 (while scoring): no clearance or citizenship rule matches"))
    else:
        print(paint("  Add --text \"posting text\" to also test the years-of-experience and clearance rules.", "gray"))
    print(paint("  Stage 4 (the detailed check: HARD_REQ_KINDS, DROP_ON_MISSING_KINDS) needs the whole posting and the model; it isn't tested here.", "gray"))
    print()
    print(paint("This job would be skipped." if blocked else "Nothing tested here would skip this job.", "white", True))


# ------------------------------------------------------------------------------------ main
def values_for_edit(profile: str | None) -> dict:
    """Like effective_values, for showing "now" while you change a setting. A profile that has no resume.json yet (one just
    created) can't be loaded, so it shows the shared defaults instead of stopping."""
    if profile and profile != PL.DEFAULTS and not (PL.profile_dir(profile) / "resume.json").is_file():
        return effective_values(None)
    return effective_values(profile)


def main() -> None:
    parser = argparse.ArgumentParser(description="See and change settings.", epilog=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command")
    for name in (None, "show"):
        p = sub.add_parser("show", help="settings with their values and sources") if name else parser
        p.add_argument("--profile", help="the profile to show (default: DEFAULT_PROFILE)")
        p.add_argument("--all", action="store_true", help="every setting, not just the everyday ones")
    p = sub.add_parser("explain", help="what a setting does")
    p.add_argument("name")
    p = sub.add_parser("set", help="change a setting")
    p.add_argument("name")
    p.add_argument("value")
    p.add_argument("--profile", help="change it for this profile only")
    p.add_argument("--global", dest="is_global", action="store_true", help="change the shared default in config\\")
    p.add_argument("--dry-run", action="store_true", help="show the change without writing it")
    p = sub.add_parser("wizard", help="plain questions about how the program runs; writes your answers")
    p.add_argument("--profile", help="save to this profile")
    p.add_argument("--global", dest="is_global", action="store_true", help="save the shared defaults in config\\")
    p = sub.add_parser("why", help="why a job would be skipped")
    p.add_argument("title")
    p.add_argument("--company", default="")
    p.add_argument("--text", default="", help="the posting text, to test the experience and clearance rules too")
    p.add_argument("--profile", help="the profile whose rules to use (default: DEFAULT_PROFILE)")
    args = parser.parse_args()
    if args.command == "wizard":
        from tools import wizard
        raise SystemExit(wizard.run(args.profile, args.is_global))
    {"explain": cmd_explain, "set": cmd_set, "why": cmd_why}.get(args.command, cmd_show)(args)


if __name__ == "__main__":
    main()
