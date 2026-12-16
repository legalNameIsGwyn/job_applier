"""Where a job can be applied to: the employer's own link, the company job boards, and why a job can't be filled."""

from applying.links.ats_detect import application_url, detect_ats, IMPLEMENTED, site_key
from applying.links.link_markers import EASY_APPLY, NO_LINK, NO_LINK_MARKERS, RECHECKABLE_MARKERS
from config.apply_settings import ENABLED_SITES, FIND_LINKS_MAX
from config.settings import DB_PATH
from console.lines import tag
from db.writes import clear_missing_link_markers
from db.writes import set_apply_url


def target_for(job: dict) -> tuple[str | None, str | None, str | None]:
    """(url to open, ATS name, reason it can't be filled or None).

    Uses the employer's own link (apply_url) when there is one; otherwise the job-board link,
    which only works if that link itself is a Greenhouse / Lever / Ashby page.
    """
    marker = job.get("apply_url")
    if marker in NO_LINK_MARKERS:
        site = detect_ats(job["job_url"])
        if marker == EASY_APPLY:
            why = ("LinkedIn Easy Apply: LinkedIn's own form, which isn't supported yet "
                   "(use --set-url if you find the employer's link)")
        elif site == "indeed":
            why = ("Indeed job with no employer link: Indeed's own forms aren't supported yet "
                   "(use --set-url if you find the employer's link)")
        else:
            why = "no employer application link found yet (use --set-url if you have it, or --recheck-links to search again)"
        return job["job_url"], site, why
    link = job.get("apply_url") or job["job_url"]
    ats = detect_ats(link)
    if ats == "linkedin" and not job.get("apply_url"):
        return link, ats, "employer link not looked up yet (raise LINKEDIN_CLICK_MAX, or run again)"
    if ats == "indeed" and not marker:
        return link, ats, "Indeed job: employer link not found (Indeed link-finding isn't built yet; use --set-url)"
    if ats is None:
        return link, None, "not a supported application site (use --set-url to give the employer's link)"
    if ats == "jobboard":
        return link, ats, "that's a job board, not an application page (use --set-url with the employer's link)"
    key = site_key(ats)
    if not ENABLED_SITES.get(key, key == "generic"):   # "generic" is on unless you turn it off
        return link, ats, f"{key} is turned off in config/apply_settings.py"
    if ats not in IMPLEMENTED:
        return link, ats, f"the {ats} filler isn't built yet"
    return application_url(ats, link), ats, None


def find_employer_links(jobs: list[dict]) -> int:
    """Find the employer's application link for jobs that don't have one yet.

    LinkedIn hides that link from logged-out visitors, so each job is looked up on the company's
    own public Greenhouse / Lever / Ashby board (same company and title). The result is saved:
    the link if found, or "none" so the job isn't searched for again. Returns how many were searched.
    """
    try:
        from applying.links.company_boards import LinkFinder
    except ImportError:
        tag("APPLY", "ats_lookup.py not found; skipping the company-board search.")
        return 0

    todo = [j for j in jobs if not j.get("apply_url") and "linkedin.com" in j["job_url"]][:FIND_LINKS_MAX]
    if not todo:
        return 0
    tag("APPLY", f"Searching company job boards (Greenhouse, Lever, Ashby) for {len(todo)} job(s)...")
    finder, found = LinkFinder(), 0
    for job in todo:
        link = finder.find(job["company"], job["title"], job.get("location", ""))
        set_apply_url(job["job_url"], link or NO_LINK)
        job["apply_url"] = link or NO_LINK
        found += bool(link)
    tag("APPLY", f"Found a direct application page for {found} of {len(todo)}.")
    return len(todo)


def forget_missing_links(db_path: str = DB_PATH) -> int:
    """Clear every "none" marker so those jobs are searched for again."""
    return clear_missing_link_markers(RECHECKABLE_MARKERS, db_path)
