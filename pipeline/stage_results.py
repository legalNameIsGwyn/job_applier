"""Stage 5 of find.py: this run's counts and its best jobs in full."""

from config.settings import DB_PATH
from console.job_card import job_block
from console.layout import section
from console.lines import say, step
from db.queries import get_jobs
from documents.application_maker import choose_mode

TOP_THIS_RUN = 10   # jobs shown in full under "Top matches this run"


def doc_mode(job: dict, min_score: float) -> str | None:
    """The tailoring mode a job would get, or None if it scores too low for documents."""
    if (job.get("match_score") or 0) < min_score:
        return None
    try:
        return choose_mode(job)[0]
    except ValueError:
        return None


def show_results(results: list, filtered: int, duplicates: int, min_score: float) -> set[str]:
    """Stage 5: counts for this run and the best jobs in full. Returns the URLs shown in full."""
    step("RESULTS", "This run's best jobs, with what the posting asks for and where you fall short.")
    print()
    say("scored", f"{len(results)} this run · filtered {filtered} · duplicates {duplicates}")
    say("database", str(DB_PATH), "gray")

    best = [job for score, job in sorted(results, key=lambda r: r[0], reverse=True) if score > 0][:TOP_THIS_RUN]
    if not best:
        return set()
    # Read them back: the database has compat_missing, matched skills and gaps in one place.
    stored = {j["job_url"]: j for j in get_jobs(1000, "top", days=2, include_zero=False)}
    print()
    print(section("TOP MATCHES THIS RUN"))
    for job in best:
        full = stored.get(job["job_url"], job)
        print()
        job_block(full, doc_mode(full, min_score))
    return {j["job_url"] for j in best}
