"""python -m tools.settings explain NAME."""

import re

from config import profile_loader as PL
from console.colors import paint
from settings_tools.catalogue import canonical, default_value, preset_groups, preset_of, read_config
from settings_tools.terminal import short


def code_users(name: str) -> list:
    pattern = re.compile(rf"\b{name}\b")
    users = []
    for path in sorted(PL.PROJECT_DIR.rglob("*.py")):
        rel = path.relative_to(PL.PROJECT_DIR)
        if rel.parts[0] in ("config", "profiles", ".git", "venv", ".venv") or "site-packages" in rel.parts or (rel.parts[0] == "settings_tools" and rel.name != "wizard.py"):
            continue
        try:
            if pattern.search(path.read_text(encoding="utf-8")):
                users.append(str(rel).replace("/", "\\"))
        except (OSError, UnicodeDecodeError):
            continue
    return users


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
