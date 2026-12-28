"""Where a job can be applied to: the employer's own link, the company job boards, and why a job can't be filled."""

from applying.links.ats_detect import application_url, detect_ats, IMPLEMENTED, site_key
from applying.links.link_markers import EASY_APPLY, NO_LINK, NO_LINK_MARKERS, RECHECKABLE_MARKERS
from config.apply_settings import ENABLED_SITES, FIND_LINKS_MAX
from config.settings import DB_PATH
from db.writes import clear_missing_link_markers
from db.writes import set_apply_url
from scraping import freehire
from views import ui


def follow_freehire_link(job: dict) -> None:
    """A freehire job with no apply_url yet: follow freehire's apply redirect once to find the page it leads to
    (the employer's posting, or the board freehire found it on), and save it as the job's apply_url."""
    if job.get("apply_url") or not freehire.is_freehire_link(job.get("job_url")):
        return
    link = freehire.resolve_apply_link(job["job_url"])
    if link:
        set_apply_url(job["job_url"], link)
        job["apply_url"] = link


def leads_to_linkedin(job: dict) -> bool:
    """A LinkedIn job, or a freehire job whose apply link leads to LinkedIn. (Only those freehire jobs are ever marked NO_LINK.)"""
    if "linkedin.com" in job["job_url"]:
        return True
    link = job.get("apply_url")
    return freehire.is_freehire_link(job["job_url"]) and (link == NO_LINK or detect_ats(link) == "linkedin")


def linkedin_page(job: dict) -> str | None:
    """The LinkedIn posting to open for a job that leads_to_linkedin, or None if there is none to open.

    The NO_LINK marker takes the place of a freehire job's LinkedIn link, so freehire is asked for it again. If freehire now
    leads somewhere else (the employer's page), that is saved as the job's apply_url and LinkedIn isn't needed."""
    if "linkedin.com" in job["job_url"]:
        return job["job_url"]
    if detect_ats(job.get("apply_url")) == "linkedin":
        return job["apply_url"]
    link = freehire.resolve_apply_link(job["job_url"])
    if link and detect_ats(link) != "linkedin":
        set_apply_url(job["job_url"], link)
        job["apply_url"] = link
        return None
    return link


def target_for(job: dict) -> tuple[str | None, str | None, str | None]:
    """(url to open, ATS name, reason it can't be filled or None).

    Uses the employer's own link (apply_url) when there is one; otherwise the job-board link,
    which only works if that link itself is a Greenhouse / Lever / Ashby page.
    A freehire job's apply_url is looked up the first time it is needed (follow_freehire_link).
    """
    follow_freehire_link(job)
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
    if freehire.is_freehire_link(job["job_url"]) and not marker:
        return job["job_url"], None, "freehire didn't say where to apply (use --set-url if you have the employer's link)"
    link = job.get("apply_url") or job["job_url"]
    ats = detect_ats(link)
    if ats == "indeed" and freehire.is_freehire_link(job["job_url"]):
        return link, ats, ("freehire lists this job from Indeed, which hides the employer's link "
                           "(open it, then use --set-url with the employer's link)")
    if ats == "linkedin" and (not job.get("apply_url") or freehire.is_freehire_link(job["job_url"])):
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
    freehire jobs that lead to LinkedIn are searched for too.
    """
    try:
        from applying.links.company_boards import LinkFinder
    except ImportError:
        ui.tag("APPLY", "ats_lookup.py not found; skipping the company-board search.")
        return 0

    for job in jobs:
        follow_freehire_link(job)
    todo = [j for j in jobs if j.get("apply_url") not in NO_LINK_MARKERS and leads_to_linkedin(j)
            and (not j.get("apply_url") or freehire.is_freehire_link(j["job_url"]))][:FIND_LINKS_MAX]
    if not todo:
        return 0
    ui.tag("APPLY", f"Searching company job boards (Greenhouse, Lever, Ashby) for {len(todo)} job(s)...")
    finder, found = LinkFinder(), 0
    for job in todo:
        link = finder.find(job["company"], job["title"], job.get("location", ""))
        set_apply_url(job["job_url"], link or NO_LINK)
        job["apply_url"] = link or NO_LINK
        found += bool(link)
    ui.tag("APPLY", f"Found a direct application page for {found} of {len(todo)}.")
    return len(todo)


def forget_missing_links(db_path: str = DB_PATH) -> int:
    """Clear every "none" marker so those jobs are searched for again."""
    return clear_missing_link_markers(RECHECKABLE_MARKERS, db_path)
