"""Mark jobs that need a sign-in, so they are left out (applying/sign_in.py). Workday jobs, and jobs on sites that asked for one before, count already.

    python -m tools.signin                  # the jobs that met a sign-in page or that you marked, and the sites remembered from them
    python -m tools.signin mark JOB         # this one needs a sign-in
    python -m tools.signin unmark JOB       # it doesn't (it still counts when another job on that site needed one, or it is a Workday job)
    python -m tools.signin clear SITE       # a site that stopped the bot: let the program try its jobs again (until it is stopped once more)

JOB is the job's number (the # column of tools.show_jobs), its URL, or part of the company or title.
"""

import argparse
import sys

from applying.sign_in import mark, marked
from console.lines import tag
from db import tracking
from db.profile_cli import add_profile_arguments, select_profile_from_args
from db.sign_in_sites import blocked, clear, known
from db.writes import init_db


def _pick(ref: str) -> str:
    url, matches = tracking.resolve(ref)
    if url:
        return url
    if not matches:
        sys.exit(f"[SIGNIN] No job matches '{ref}'. Use the # from  python -m tools.show_jobs , a URL, or part of the company.")
    tag("SIGNIN", f"'{ref}' matches {len(matches)} jobs. Be more specific (use the # number):")
    for r in matches:
        print(f"   #{r['id']:<5} {r['company']} - {r['title']}")
    sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Mark jobs that need a sign-in, so they are left out.")
    add_profile_arguments(parser)
    parser.add_argument("command", nargs="?", choices=["list", "mark", "unmark", "clear"], default="list")
    parser.add_argument("job", nargs="?", help="a job, or for clear a site such as icims.com")
    args = parser.parse_args()
    select_profile_from_args(args)
    init_db()
    if args.command == "list":
        jobs = marked()
        tag("SIGNIN", f"{len(jobs)} job(s) marked. Sites that asked for a sign-in: {', '.join(sorted(known())) or 'none yet'}")
        for j in jobs:
            print(f"   #{j['id']:<5} {j['company']} - {j['title']}")
        walls = sorted(blocked())
        tag("SIGNIN", f"Sites that stopped the bot (their jobs go to you): {', '.join(walls) or 'none yet'}"
            + ("\n         To let the program try one again:  python -m tools.signin clear SITE" if walls else ""))
        return
    if args.command == "clear":
        if not args.job:
            parser.error("clear needs a site, as  python -m tools.signin  lists them")
        if not clear(args.job):
            sys.exit(f"[SIGNIN] {args.job} isn't a site that stopped the bot. Those are: {', '.join(sorted(blocked())) or 'none'}")
        tag("SIGNIN", f"Cleared: the program tries {args.job.strip().lower()} again. A job that met the check, or that you chose to send yourself, stays yours.")
        return
    if not args.job:
        parser.error(f"{args.command} needs a job")
    url = _pick(args.job)
    if not mark(url, args.command == "mark"):
        sys.exit(f"[SIGNIN] {url} isn't in the database.")
    tag("SIGNIN", "Marked: it is left out, and so are other jobs on its site. To do them:  python apply.py --sign-in" if args.command == "mark" else "Unmarked.")


if __name__ == "__main__":
    main()
