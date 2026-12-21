"""Mark jobs that need a sign-in, so they are left out (applying/sign_in.py). Workday jobs, and jobs on sites that asked for one before, count already.

    python -m tools.signin                  # the jobs that met a sign-in page or that you marked, and the sites remembered from them
    python -m tools.signin mark JOB         # this one needs a sign-in
    python -m tools.signin unmark JOB       # it doesn't (it still counts when another job on that site needed one, or it is a Workday job)

JOB is the job's number (the # column of tools.show_jobs), its URL, or part of the company or title.
"""

import argparse
import sys

from applying.sign_in import mark, marked
from console.lines import tag
from db import tracking
from db.profile_cli import add_profile_arguments, select_profile_from_args
from db.sign_in_sites import known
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
    parser.add_argument("command", nargs="?", choices=["list", "mark", "unmark"], default="list")
    parser.add_argument("job", nargs="?")
    args = parser.parse_args()
    select_profile_from_args(args)
    init_db()
    if args.command == "list":
        jobs = marked()
        tag("SIGNIN", f"{len(jobs)} job(s) marked. Sites that asked for a sign-in: {', '.join(sorted(known())) or 'none yet'}")
        for j in jobs:
            print(f"   #{j['id']:<5} {j['company']} - {j['title']}")
        return
    if not args.job:
        parser.error(f"{args.command} needs a job")
    url = _pick(args.job)
    if not mark(url, args.command == "mark"):
        sys.exit(f"[SIGNIN] {url} isn't in the database.")
    tag("SIGNIN", "Marked: it is left out, and so are other jobs on its site. To do them:  python apply.py --sign-in" if args.command == "mark" else "Unmarked.")


if __name__ == "__main__":
    main()
