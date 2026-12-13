"""Add one job to the pipeline from its link.

    python -m tools.addjob URL            check the link, read the posting, and show what was found
    python -m tools.addjob URL --check    only check the link (no network, nothing opened)

LinkedIn and Indeed job links work. The posting is read with the active profile's settings (--profile NAME).
This step saves nothing and applies to nothing; later steps (scoring, documents, applying) build on it.
"""

import argparse
import sys

from core.console import decision, job_head, say, tag
from intake import IntakeError, fetch, identify


def show(posting) -> None:
    job_head(posting.title or "(no title found)", posting.company or "(no company found)", posting.job_url)
    say("site", posting.site)
    say("location", posting.location or "(none found)")
    if posting.salary:
        say("pay", posting.salary)
    if posting.applicants is not None:
        say("applicants", str(posting.applicants))
    if posting.apply_url:
        say("apply link", posting.apply_url)
    text = posting.description
    say("description", f"{len(text)} characters" + (f": {text[:160]!r}..." if text else ""))
    if posting.closed:
        decision("bad", "this posting says it is closed")
    for note in posting.notes:
        decision("warn", note)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Add one job to the pipeline from its link.")
    parser.add_argument("url", help="a LinkedIn or Indeed job link")
    parser.add_argument("--check", action="store_true", help="only check that the link is usable")
    parser.add_argument("--profile", metavar="NAME", help="which profile's settings to use (default: DEFAULT_PROFILE)")
    args = parser.parse_args(argv)
    try:
        source, url = identify(args.url)
        tag("ADDJOB", f"{source.NAME}: {url}", "ok")
        if args.check:
            return 0
        tag("ADDJOB", "Reading the posting...")
        posting = fetch(args.url)
    except IntakeError as e:
        tag("ADDJOB", str(e), "bad")
        return 2
    show(posting)
    return 1 if posting.missing() == ["title", "company", "location", "description"] else 0


if __name__ == "__main__":
    sys.exit(main())
