"""python -m tools.settings show."""

from config import profile_loader as PL
from console.colors import paint
from settings_tools.catalogue import all_settings, MAIN_FILES, read_config
from settings_tools.effective import effective_values, resolve_profile, source_of
from settings_tools.terminal import short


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
