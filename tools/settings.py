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

from settings_tools import wizard
from settings_tools.editor import cmd_set
from settings_tools.explain import cmd_explain
from settings_tools.show import cmd_show
from settings_tools.why import cmd_why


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
        raise SystemExit(wizard.run(args.profile, args.is_global))
    {"explain": cmd_explain, "set": cmd_set, "why": cmd_why}.get(args.command, cmd_show)(args)


if __name__ == "__main__":
    main()
