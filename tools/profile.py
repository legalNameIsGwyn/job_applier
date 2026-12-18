"""Create, inspect and check profiles.

    python -m tools.profile list                 # every profile, with its resume and data status
    python -m tools.profile new NAME             # guided setup: asks a few questions and writes the profile
    python -m tools.profile new NAME --extends admin --location "Austin, TX" [--address "1 Main St" --zip 78701]
                                                 # the same profile somewhere else, in one command (repeat
                                                 # --address/--zip for more; the first is used when applying)
    python -m tools.profile show NAME            # what the profile changes, and where each value comes from
    python -m tools.profile check NAME           # validate it without running anything
    python -m tools.profile rename OLD NEW       # move the folder and keep its scores, ratings and history

A profile is a folder, profiles/NAME/, holding profile.py (only the settings that differ from the shared
defaults), resume.json and applications/. It exists as soon as profile.py does. Use it with
python find.py --profile NAME (every other command takes --profile too).
"""

import os

os.environ["JOB_PROFILE"] = "_defaults"   # manage profiles without loading any of them (must come first)

import argparse

from config import profile_loader as PL
from profile_tools.check import cmd_check
from profile_tools.new_interview import cmd_new
from profile_tools.new_location import cmd_new_location
from profile_tools.rename import cmd_rename
from profile_tools.show_list import cmd_list, cmd_show
from profile_tools.terminal import fail

def main() -> None:
    parser = argparse.ArgumentParser(description="Create, inspect and check profiles.", epilog=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="every profile")
    new = sub.add_parser("new", help="guided setup for a new profile")
    new.add_argument("name")
    new.add_argument("--extends", metavar="PARENT", help="with --location: copy nothing, inherit everything from PARENT")
    new.add_argument("--location", metavar="PLACE", help='with --extends: where this profile searches, like "Austin, TX"')
    new.add_argument("--address", action="append", metavar="STREET", help="address to apply with (repeat for more; first is used)")
    new.add_argument("--zip", action="append", metavar="ZIP", help="zip for each --address, in the same order")
    for cmd, text in (("show", "what a profile changes"), ("check", "validate a profile")):
        sub.add_parser(cmd, help=text).add_argument("name")
    rename = sub.add_parser("rename", help="rename a profile and keep its data")
    rename.add_argument("old")
    rename.add_argument("new")
    args = parser.parse_args()
    try:
        if args.cmd == "new" and (args.extends or args.location):
            if not (args.extends and args.location):
                fail("--extends and --location go together, e.g. new admin-austin --extends admin --location \"Austin, TX\"")
            cmd_new_location(args.name, args.extends, args.location, args.address, args.zip)
            return
        if args.cmd == "new" and (args.address or args.zip):
            fail("--address and --zip only work with --extends and --location")
        {"list": lambda: cmd_list(), "new": lambda: cmd_new(args.name) if args.cmd == "new" else None,
         "show": lambda: cmd_show(args.name) if args.cmd == "show" else None,
         "check": lambda: cmd_check(args.name) if args.cmd == "check" else None,
         "rename": lambda: cmd_rename(args.old, args.new) if args.cmd == "rename" else None}[args.cmd]()
    except PL.ProfileError as e:
        fail(str(e))


if __name__ == "__main__":
    main()
