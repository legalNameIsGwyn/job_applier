"""python -m tools.profile new NAME --extends PARENT --location PLACE: the same profile, somewhere else, in one command.

The new profile stores only its location; every other setting and the whole resume come from PARENT. Addresses are
written to the new resume.json in the order given: the first one is used when applying, the rest are kept so you can
move one to the top later.
"""

import json
import re

from config import profile_loader as PL
from console.colors import good, paint
from console.prompts import ask_text
from profile_tools.render_profile import render_profile
from profile_tools.terminal import fail, note


def cmd_new_location(name: str, parent: str, location: str, addresses: list[str] | None, zips: list[str] | None) -> None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name):
        fail("Profile names use lowercase letters, digits, - and _, and can't start with _ (that's for templates).")
    if PL.profile_file(name).exists():
        fail(f"Profile '{name}' already exists ({PL.profile_file(name)}). Edit that file, or pick another name.")
    if parent not in PL.list_profiles():
        fail(f"There's no profile '{parent}' to extend. python -m tools.profile list shows them.")
    if not (PL.profile_dir(parent) / "resume.json").is_file():
        fail(f"Profile '{parent}' has no resume.json, so there's nothing to extend.")
    location = location.strip()
    if not location:
        fail('--location needs a place, like --location "Austin, TX"')
    PL.resolve(parent)   # a broken parent fails here, before anything is written

    addresses, zips = list(addresses or []), list(zips or [])
    if zips and len(zips) != len(addresses):
        fail(f"Give one --zip per --address ({len(addresses)} address(es), {len(zips)} zip(s)), or no --zip at all.")
    if not addresses:   # ask once; Enter skips, and the parent's address is used
        note(f"The address to apply with for jobs in {location}. Press Enter to use {parent}'s address.")
        street = ask_text("Street address", "").strip()
        if street:
            addresses, zips = [street], [ask_text("Zip", "").strip()]
    entries = [{"address": a.strip(), **({"zip": z.strip()} if z.strip() else {})}
               for a, z in zip(addresses, zips or [""] * len(addresses)) if a.strip()]

    resume = {"extends": parent}
    if entries:   # with no address, the parent's whole contact (city included) is used, so forms stay consistent
        contact = {"location": location, **entries[0]}   # the one used when applying
        if len(entries) > 1:
            contact["addresses"] = {location: entries}   # all of them, first first; reorder to switch
        resume["contact"] = contact

    folder = PL.profile_dir(name)
    (folder / "applications").mkdir(parents=True, exist_ok=True)
    PL.profile_file(name).write_text(
        render_profile(name, f"{parent}, searching around {location}", parent, {"LOCATION": location}), encoding="utf-8")
    (folder / "resume.json").write_text(json.dumps(resume, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print()
    print(good(f"Created profiles\\{name}\\  (profile.py, resume.json, applications\\): {parent}, in {location}"))
    if entries:
        print(f"  Applies with: {entries[0]['address']}" + (f" ({len(entries) - 1} more kept)" if len(entries) > 1 else ""))
    else:
        print(f"  Applies with {parent}'s address (none given). Add one under \"contact\" in profiles\\{name}\\resume.json.")
    print(paint("Next", "white", True))
    print(f"  1. python -m tools.profile check {name}")
    print(f"  2. python find.py --profile {name}")
