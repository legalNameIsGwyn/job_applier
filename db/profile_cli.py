"""The --profile option that every command shares."""

from config.settings import DB_PATH, DEFAULT_PROFILE
from db.active_profile import select_profile


def add_profile_arguments(parser) -> None:
    """Adds --profile to a script's argparse parser. (The config loader reads it from the command line first.)"""
    parser.add_argument("--profile", metavar="NAME",
                        help=f"which profile to use (default: {DEFAULT_PROFILE}, set in config/settings.py)")


def select_profile_from_args(args, db_path=DB_PATH) -> str:
    return select_profile(args.profile, db_path)
