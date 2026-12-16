"""Generate a tailored resume and cover letter (.docx) for scored jobs.

The local Ollama model only chooses WHAT to emphasize (summary wording, skill
order, which projects to show) and writes the cover letter body. Everything
else (employers, titles, dates, education, bullet text) is copied verbatim from
resume.json, so the resume cannot contain invented experience.

Usage (from the project folder):
    python -m documents --top 5                  # best 5 jobs scoring >= 6
    python -m documents --top 10 --min-score 7 --days 3
    python -m documents --url https://www.linkedin.com/jobs/view/123...
    python -m documents --top 5 --force          # regenerate existing ones
    python -m documents --top 5 --profile it_support
    python -m documents --url <job url> --bridges-only                     # show proposed bridge lines
    python -m documents --url <job url> --bridges-only --suggest-bridges   # accept, edit or skip each one
    python -m documents --url <job url> --mode bridge --suggest-bridges   # check each bridge line first
    python -m documents --url <job url> --bridges-only                     # only show proposed bridge lines

Modes (TAILOR_MODE in config/settings.py; "auto" picks one per job from its compatibility percentage):
    standard     the posting's wording, your real skills and projects
    bridge       also connects real experience to requirements you lack, one honest sentence each
    boilerplate  your resume as written plus a short general letter, for jobs far from your background
    

Output goes to the applications folder (APPLICATIONS_DIR in config/settings.py), one
subfolder per job: a resume, a cover letter and notes.txt (job link plus anything to
double-check). The file and folder names are built from your resume.json name and the job;
see the file-name templates in config/settings.py. Always read the cover letter before sending it.
"""

import argparse

from console.lines import decision, job_head, say, step
from db.job_queries import get_job_by_url, get_jobs
from db.profile_cli import add_profile_arguments, select_profile_from_args
from documents.bridges import bridge_line, review_bridges, suggest_bridges
from documents.create import create_application
from documents.modes import MODES
from documents.naming import OUTPUT_DIR
from llm.ollama_client import MODEL
from scoring.resume_loader import load_resume

if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Generate tailored resumes and cover letters.")
    p.add_argument("--top", type=int, help="generate for the top N scored jobs")
    p.add_argument("--url", help="generate for one job already in the database")
    p.add_argument("--min-score", type=float, default=6, help="with --top: minimum score (default 6)")
    p.add_argument("--days", type=int, help="with --top: only jobs scored in the last N days")
    p.add_argument("--force", action="store_true", help="regenerate even if the folder exists")
    p.add_argument("--mode", choices=("auto",) + MODES, help="tailoring mode (default: TAILOR_MODE in config/settings.py)")
    p.add_argument("--suggest-bridges", action="store_true",
                   help="check each proposed bridge line before it is used (uses bridge mode unless --mode says otherwise)")
    p.add_argument("--bridges-only", action="store_true", help="only show the proposed bridge lines; make no documents")
    add_profile_arguments(p)
    args = p.parse_args()
    select_profile_from_args(args)

    if args.url:
        job = get_job_by_url(args.url)
        if not job:
            raise SystemExit("That URL isn't in the database. Run find.py first.")
        jobs = [job]
    elif args.top:
        jobs = get_jobs(args.top, "top", min_score=args.min_score, days=args.days, include_zero=False)
    else:
        raise SystemExit("Use --top N or --url JOB_URL (see --help).")

    if args.bridges_only:
        resume = load_resume()
        for job in jobs:
            print()
            job_head(job["title"], job["company"], job["job_url"])
            found = suggest_bridges(job, resume)
            if found and args.suggest_bridges:
                found = review_bridges(found)
            for b in found:
                bridge_line(b, show_source=True)
            if not found:
                say("bridge", "nothing on the resume honestly connects to this job's gaps", "gray")
        raise SystemExit(0)
    
    mode = args.mode or ("bridge" if args.suggest_bridges else None)

    step(None, "DOCUMENTS", f"{len(jobs)} job(s), model: {MODEL}")
    made, failures = 0, 0
    for job in jobs:
        print()
        job_head(job["title"], job["company"], job["job_url"])
        try:
            if create_application(job, force=args.force, mode=mode, review=args.suggest_bridges):
                made += 1
            failures = 0
        except Exception as e:
            failures += 1
            decision("bad", f"failed: {e}")
            if failures >= 3:
                decision("bad", "stopped: 3 failures in a row. Is Ollama running?")
                break
    print()
    say("result", f"{made} created in {OUTPUT_DIR}")
