"""python -m tools.settings why "Job title": which of your rules would skip a job."""

from config import profile_loader as PL
from console.colors import bad, good, paint, warn


def cmd_why(args) -> None:
    from filtering.title_company import filter_reason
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
            print(bad("Stage 2 (after the description): " + reason.replace("Filtered: ", "")) + paint(f"   ← {setting('SKIP_LOW_PAY' if 'pays at most' in reason else 'MAX_MIN_YEARS')}", "yellow"))
        else:
            print(good("Stage 2 (after the description): the years of experience and the pay are fine"))
        try:
            from filtering.hard_blockers import blocked_reason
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
        print(paint("  Add --text \"posting text\" to also test the years-of-experience, pay and clearance rules.", "gray"))
    print(paint("  Stage 4 (the detailed check: HARD_REQ_KINDS, DROP_ON_MISSING_KINDS) needs the whole posting and the model; it isn't tested here.", "gray"))
    print()
    print(paint("This job would be skipped." if blocked else "Nothing tested here would skip this job.", "white", True))
