"""Add one job to the pipeline from its link: read it, score it, make its documents, and apply.

    python -m tools.addjob URL                 read, score, make documents, then apply with you at the keyboard (semi)
    python -m tools.addjob URL --mode auto     the same, but nothing is asked: your SUBMIT_MODE decides about Submit
    python -m tools.addjob URL --no-apply      stop after the documents
    python -m tools.addjob URL --read-only     only read the posting and show it (saves nothing)
    python -m tools.addjob URL --check         only check that the link is usable (no network)

LinkedIn, Indeed and freehire job links work. Everything uses the active profile (--profile NAME): its filters, minimum score and
resume. Your filters don't block a job you chose yourself, but they are shown, and you are asked whether to go on
(--mode auto sets the job aside on the parked list instead; --ignore-filters goes on without asking).
A job you already applied to stops here unless you add --again. semi works like  apply.py --url URL --submit;
auto works like  apply.py --url URL --full-auto.
"""

import argparse
import sys

from add_job.identify_link import identify
from add_job.types import IntakeError
from add_job.steps import READ_ONLY_STAGES, Run, run_stages, STAGES
from views import ui


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Add one job to the pipeline from its link.")
    parser.add_argument("url", help="a LinkedIn, Indeed or freehire job link")
    parser.add_argument("--mode", choices=["semi", "auto"], default="semi",
                        help="semi (default): you answer questions and confirm Submit. auto: nothing is asked; SUBMIT_MODE decides")
    parser.add_argument("--no-apply", action="store_true", help="stop after scoring and making the documents")
    parser.add_argument("--read-only", action="store_true", help="only read the posting and show it; save nothing")
    parser.add_argument("--check", action="store_true", help="only check that the link is usable")
    parser.add_argument("--again", action="store_true", help="go on even if you already applied to this job")
    parser.add_argument("--ignore-filters", action="store_true",
                        help="go on past filter hits and a low score without asking (they are still shown)")
    parser.add_argument("--profile", metavar="NAME", help="which profile to use (default: DEFAULT_PROFILE)")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.check:
        try:
            source, url = identify(args.url)
        except IntakeError as e:
            ui.tag("ADDJOB", str(e), "bad")
            return 2
        ui.tag("ADDJOB", f"{source.NAME}: {url}", "ok")
        return 0
    run = Run(args.url, mode=args.mode, no_apply=args.no_apply, again=args.again,
              ignore_filters=args.ignore_filters, profile=args.profile)
    if args.read_only:
        from add_job.adapters import Services
        svc = Services(database=False)   # reading needs no database
        return run_stages(run, svc, READ_ONLY_STAGES)
    from db.profile_cli import select_profile_from_args
    select_profile_from_args(args)
    from add_job.adapters import Services
    return run_stages(run, Services(), STAGES)


if __name__ == "__main__":
    sys.exit(main())
