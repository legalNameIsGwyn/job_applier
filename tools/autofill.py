"""The helper for the Firefox extension: fills the form you have open when you press its button. Ctrl-C stops it.

    python -m tools.autofill                     # answers with your default profile
    python -m tools.autofill --profile software

Only this window answers the extension: close it, and the extension can't fill anything. It never submits a form.
Setting it up: docs/firefox-extension.md
"""

import argparse
import sys

from autofill.routes import Routes
from autofill.server import Helper, KEY_FILE, PORT, load_key
from db.profile_cli import add_profile_arguments, select_profile_from_args
from db.writes import init_db
from views import ui


def main() -> None:
    parser = argparse.ArgumentParser(description="Answers the Firefox extension. Ctrl-C stops it.")
    add_profile_arguments(parser)
    args = parser.parse_args()
    profile = select_profile_from_args(args)
    init_db()
    key = load_key()
    try:
        helper = Helper(Routes().all, profile, key)
    except OSError as e:
        sys.exit(f"[AUTOFILL] Couldn't listen on port {PORT}: {e}\n           Is the helper already running in another window?")
    ui.tag("AUTOFILL", f"Ready, with the profile '{profile}'. Open a job form in Firefox and press the extension's button. Ctrl-C stops this.")
    print(f"           Key for the extension (asked once): {key}\n           It is saved in {KEY_FILE}")   # print: the key stays out of the log
    try:
        helper.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        helper.server_close()
    ui.tag("AUTOFILL", "Stopped.")


if __name__ == "__main__":
    main()
