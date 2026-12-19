"""The whole find.py run: every stage in order, then the summary."""

from datetime import datetime

import config.settings as _settings
from runtime.run_mode import full_auto
from config.settings import (
    HOURS_OLD, MAKE_DOCS, MAX_CONSECUTIVE_FAILURES, MAX_DOCS_PER_RUN, MIN_SCORE, RESULTS_WANTED,
)
from scoring.resume_loader import load_resume
from llm.ollama_client import MODEL
from sheet.auto_sync import auto_sync
from db.writes import init_db
from db.active_profile import active_profile_name
from pipeline.stage_descriptions import fetch_descriptions
from pipeline.stage_documents import generate_documents
from pipeline.stage_prefilter import prefilter
from pipeline.stage_recheck import ask_unanswered, recheck_saved
from pipeline.stage_results import show_results
from pipeline.stage_scoring import score_jobs
from pipeline.stage_scrape import new_jobs, read_given_links, scrape
from views import ui


def show_summary(already_shown: set[str] | None = None) -> None:
    """Print the end-of-run summary (SUMMARY_AFTER_RUN in config/settings.py). Never breaks a run.

    already_shown: job URLs printed in full in stage 5, left out of the summary's best matches.
    """
    auto_sync()   # last thing in every run: closed jobs and new documents reach the sheet, your edits reach the database
    if not getattr(_settings, "SUMMARY_AFTER_RUN", True):
        return
    try:
        from pipeline.summary import print_summary
        print_summary(already_shown=already_shown)
    except Exception as e:
        ui.decision("warn", f"summary skipped: {e}")


async def run_pipeline(
    site_names: list[str],
    search_term: str | list[str],
    location: str | list[str],
    results_wanted: int = RESULTS_WANTED,
    hours_old: int = HOURS_OLD,
    make_docs: bool = MAKE_DOCS,
    doc_min_score: float = MIN_SCORE,
    max_docs: int = MAX_DOCS_PER_RUN,
    links: list[str] | None = None,
) -> None:
    """
    Full pipeline: scrape jobs -> score with Ollama -> save to SQLite DB.

    Each job is written to the database right after it is scored, so a crash or
    Ctrl-C loses nothing, and re-running skips jobs that are already scored.

    Args:
        site_names: List of site identifiers to scrape (e.g., ["linkedin"])
        search_term: One search term, or a list of them (all are searched and merged)
        location: Where to search: one place, or a list of places (each is searched, and the results merged)
        results_wanted: Max jobs per site
        hours_old: Maximum job posting age in hours
        make_docs: After scoring, create a resume + cover letter for the best matches
        doc_min_score: Minimum score for a job to get documents
        max_docs: Most jobs to generate documents for in one run
        links: freehire job links to read instead of searching (site_names, search_term and location are then unused)

    Example:
        asyncio.run(run_pipeline(["linkedin"], ["junior software engineer", "python developer"], "Norfolk, VA"))
    """
    init_db()
    ui.banner(active_profile_name(), "FULL-AUTO (scrape)" if full_auto() else "SEMI-AUTO", MODEL, load_resume().get("name", "unknown"),
              doc_min_score, datetime.now().strftime("%a %Y-%m-%d %H:%M"))
    auto_sync()   # a status you typed in the sheet is saved before anything is scraped, scored or skipped

    search_terms = [search_term] if isinstance(search_term, str) else list(search_term)
    locations = [location] if isinstance(location, str) else list(location)
    if links:
        df = await read_given_links(links)
    else:
        df = await scrape(site_names, search_terms, locations, results_wanted, hours_old)
    if df.empty:
        ui.show()
        ui.decision("warn", "nothing to do: none of the links could be read" if links
                    else "nothing found: the scrapers returned no jobs")
        show_summary()
        return

    todo, rejected = prefilter(new_jobs(df))
    todo, closed, skipped = await fetch_descriptions(todo)
    if todo is None:   # you stopped the download
        show_summary()
        return

    if todo.empty:
        ui.show()
        ui.say("result", "nothing new to score")
        if skipped:
            ui.note("Jobs without descriptions usually mean LinkedIn is rate limiting; "
                    "wait a while or lower results_wanted.")
        unanswered = recheck_saved(set(df["job_url"]))
        if make_docs:  # still catch up on documents for jobs scored earlier
            generate_documents(doc_min_score, max_docs)
        show_summary()
        ask_unanswered(unanswered)
        return

    scored = score_jobs(todo, doc_min_score)
    unanswered = recheck_saved(set(df["job_url"]))   # before RESULTS and DOCUMENTS, so closed jobs get no documents
    shown_urls = show_results(scored.results, rejected + closed + scored.filtered, scored.duplicates, doc_min_score)

    if make_docs and scored.model_down:
        ui.show()
        ui.decision("warn", f"documents skipped: scoring failed {MAX_CONSECUTIVE_FAILURES} times in a row, so the model is "
                            "probably down. Start Ollama and run again to make them.")
    elif make_docs:
        generate_documents(doc_min_score, max_docs)

    show_summary(shown_urls)
    ask_unanswered(unanswered)
    ui.show()
