"""python -m tools.profile list / show NAME."""

import config.settings as S
from config import profile_loader as PL
from console.colors import bad, good, paint, warn
from profile_tools.lookups import application_count, db_counts, default_value, effective, resume_path
from profile_tools.terminal import banner, fail, short


def cmd_show(name: str) -> None:
    try:
        res = PL.resolve(name)
    except PL.ProfileError as e:
        fail(str(e))
    resume = resume_path(name, res)
    banner(f"Profile: {name}", " -> ".join(res.chain) + ("  (child -> parent)" if len(res.chain) > 1 else ""))
    print(f"  {paint('Folder', 'cyan')}        profiles\\{name}")
    print(f"  {paint('Resume', 'cyan')}        {resume}  " + (good("found").strip() if resume.is_file() else bad("MISSING").strip()))
    print(f"  {paint('Documents', 'cyan')}     {application_count(name)} application folder(s)")
    print(f"  {paint('Scored jobs', 'cyan')}   {db_counts().get(name, 0)}")
    problems = PL.problems(res)
    for p in problems:
        print("  " + bad(p))
    for owner, old, new in res.renamed:
        print("  " + warn(f"profiles\\{owner}\\profile.py says {old}; it is now called {new} (it still works)"))
    print()
    if not res.overrides:
        print(paint("  This profile changes nothing: every setting is the shared default.", "gray"))
        return
    print(paint(f"  {len(res.overrides)} setting(s) differ from the defaults", "white", True))
    for key in sorted(res.overrides):
        owner = res.origins[key]
        origin = paint(("this profile" if owner == name else f"from {owner}").ljust(16), "magenta")
        print(f"  {paint(key.ljust(24), 'cyan')} {origin} {short(res.overrides[key])}")
        print(f"  {' ' * 24} {' ' * 16} {paint('default: ' + short(default_value(key), 40), 'gray')}")


def cmd_list() -> None:
    names = PL.list_profiles(include_templates=True)
    counts = db_counts()
    banner("Profiles", f"{len(PL.list_profiles())} profile(s) in profiles\\")
    print(f"  default profile: {paint(S.DEFAULT_PROFILE, 'magenta', True)}  (config\\settings.py)")
    print()
    print(paint(f"  {'name':<18}{'resume':<9}{'terms':>6}{'min':>6}  {'extends':<14}{'docs':>5}{'jobs':>6}", "gray"))
    for name in names:
        try:
            res = PL.resolve(name)
        except PL.ProfileError:
            print(f"  {name:<18}" + bad("profile.py has an error: python -m tools.profile check " + name))
            continue
        terms = effective(res, "SEARCH_TERMS") or []
        mark = good("").strip() if resume_path(name, res).is_file() else bad("").strip()
        tag = paint("  template", "gray") if name.startswith("_") else ""
        print(f"  {name:<18}{mark:<9}{len(terms):>6}{effective(res, 'MIN_SCORE'):>6g}  {(res.extends or '-'):<14}"
              f"{application_count(name):>5}{counts.get(name, 0):>6}{tag}")
    leftovers = [n for n in counts if n not in names]
    if leftovers:
        print()
        for n in leftovers:
            print(warn(f"'{n}' has {counts[n]} scored job(s) in the database but no profile folder "
                       f"(restore profiles\\{n}\\ or clear it: python -m tools.reset_data db --profile {n})"))
    if not PL.list_profiles():
        print()
        print(paint("  No profiles yet. Create one with:  python -m tools.profile new NAME", "yellow"))
