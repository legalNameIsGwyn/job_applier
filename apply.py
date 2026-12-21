"""Open job applications in a browser and fill them in for you.

It clicks Submit only when you ask for it: --url <job> --submit (after you answer y), or --full-auto with SUBMIT_MODE set
to "safe-sites" or "all-sites" in config/apply_settings.py. Otherwise you press Submit yourself.

    python apply.py --list                 # which jobs qualify and where they would be filled
    python apply.py                        # fill the best jobs (APPLY_* settings)
    python apply.py --top 3                # at most 3 jobs this run
    python apply.py --min-score 8          # only jobs scoring 8+
    python apply.py --url <job url>        # one specific job from your database
    python apply.py --set-url <job url> <employer application url>
                                           # save the employer's own link for a job
    python apply.py --include-opened       # offer jobs you opened before but didn't finish
    python apply.py --recheck-links        # forget "no link found" results and search again
    python apply.py --parked               # open the jobs set aside because they needed you, best score first
    python apply.py --parked --list        # just show them
    python apply.py --login                # log in to LinkedIn by hand, once (or --login indeed)
    python apply.py --profile it_support   # use another profile's scores

LinkedIn jobs: LinkedIn hides the employer's link from logged-out visitors, so each job is searched
for on the company's public Greenhouse / Lever / Ashby job board (AUTO_FIND_LINKS in
config/apply_settings.py) and the result is saved, once per job. --recheck-links searches again.

For each job it opens the application, uploads this job's resume and cover letter (making them
first if needed), fills every field it has an answer for, and then waits. Read the form, fix
anything wrong, press Submit yourself, then tell the terminal what happened.

First time only:   pip install playwright    then    playwright install chromium
Settings: config/apply_settings.py (which jobs, which sites)   config/answers.py (the answers)
"""

import argparse

from runtime.exit_codes import EXIT_ERROR, EXIT_OK, EXIT_STOPPED, finish, log_end
from runtime.run_mode import set_full_auto
from applying.browser import login
from applying.links.employer_links import forget_missing_links
from applying.parked import run_parked
from applying.run_pass import full_auto_conflict, PARALLEL_JOBS, run, run_unattended_loop
from applying.terminal import show_banner
from config.apply_settings import APPLY_MAX_PER_RUN
from config.settings import MIN_SCORE, STALE_AFTER_DAYS
from runtime import control_file, last_run, run_lock, run_log
from runtime.stop_flag import request_stop, stop_requested
from db.writes import init_db, set_apply_url
from db.active_profile import active_profile_name
from db.profile_cli import add_profile_arguments, select_profile_from_args
from views import ui

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fill job applications in a browser. Submits only with --url and --submit, after you say y.")
    parser.add_argument("--top", type=int, default=APPLY_MAX_PER_RUN, help="most jobs to open this run")
    parser.add_argument("--min-score", type=float, default=MIN_SCORE)
    parser.add_argument("--days", type=int, default=STALE_AFTER_DAYS)
    parser.add_argument("--url", help="apply to this job (its URL in your database)")
    parser.add_argument("--set-url", nargs=2, metavar=("JOB_URL", "APPLY_URL"),
                        help="save the employer's own application link for a job")
    parser.add_argument("--include-opened", action="store_true", help="also offer jobs you opened but didn't finish")
    parser.add_argument("--recheck-links", action="store_true", help="search again for jobs marked 'no link found'")
    parser.add_argument("--login", nargs="?", const="linkedin", choices=["linkedin", "indeed"],
                        help="open the saved browser on a sign-in page so you can log in by hand")
    parser.add_argument("--parked", action="store_true", help="work through the jobs set aside because they needed you (--list shows them, --url picks one)")
    parser.add_argument("--sign-in", action="store_true", help="open the jobs that need you to sign in, in the program's window (Workday, parked at a sign-in page, or marked with tools.signin); with --parked too")
    parser.add_argument("--list", action="store_true", help="show what would be filled; open nothing")
    parser.add_argument("--parallel", type=int, default=PARALLEL_JOBS, help="applications open at once, each in its own window (1 = one at a time here)")
    parser.add_argument("--submit", action="store_true", help="with --url: after you review the filled form, click Submit for you when you answer y (on Workday and other multi-page sites, once the form reaches its last page)")
    parser.add_argument("--full-auto", action="store_true", help="unattended: never ask you anything, park what needs you, and keep going: apply, scrape, repeat")
    parser.add_argument("--cycles", type=int, default=None, help="--full-auto: stop after this many scrapes (0 = apply to what is there and never scrape)")
    add_profile_arguments(parser)
    args = parser.parse_args()
    if args.cycles is not None and (not args.full_auto or args.cycles < 0):
        parser.error("--cycles needs --full-auto and a number of 0 or more")
    if args.submit and not args.url:
        parser.error("--submit needs --url: it submits one job you name, after you review it")
    if args.submit and (args.parked or args.list or args.full_auto):
        parser.error("--submit can't be combined with --parked, --list or --full-auto")
    select_profile_from_args(args)
    run_log.start("apply", profile=active_profile_name())
    if args.full_auto:
        problem = full_auto_conflict(args)
        if problem:
            run_log.log("RUN", "refused", reason=problem)
            ui.tag("APPLY", problem, "bad")
            finish(EXIT_ERROR)
        set_full_auto(True)
    show_banner("FULL-AUTO (unattended)" if args.full_auto else "FULL-AUTO", args.min_score)
    if not (args.list or args.set_url):   # these two only read or write one value: no browser, so no lock
        run_lock.acquire_or_exit(run_lock.FULL_AUTO if args.full_auto else run_lock.ATTENDED)
        control_file.reset()
        control_file.start_watcher()
        if args.full_auto:
            last_run.note_start(active_profile_name())   # the Discord bot then asks about this run's jobs (REMOTE_JOBS)

    try:
        if args.login:
            login(args.login)
        elif args.parked:
            run_parked(args.top, args.url, args.list, min_score=args.min_score, sign_in_only=args.sign_in)
        else:
            if args.recheck_links:
                init_db()
                ui.tag("APPLY", f"Cleared {forget_missing_links()} 'no link found' result(s).")
            if args.set_url:
                init_db()
                ok = set_apply_url(*args.set_url)
                ui.tag("APPLY", "Saved." if ok else "That job URL isn't in the database.")
            else:
                if args.full_auto and not (args.list or args.url or args.top <= 0):
                    if not run_unattended_loop(args):   # apply, scrape, repeat until you stop it
                        finish(EXIT_ERROR)              # the circuit breaker ended it
                else:
                    run(args.top, args.min_score, args.days, args.include_opened, args.url, args.list, args.parallel, args.submit, sign_in_only=args.sign_in)
    except KeyboardInterrupt:
        request_stop()
    except Exception:
        log_end(EXIT_ERROR)   # the crash itself is logged by runtime/run_log.py, then Python prints it and exits 1
        raise
    finish(EXIT_STOPPED if stop_requested() else EXIT_OK)
