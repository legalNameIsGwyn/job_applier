"""Spotting that a job you are rating is a copy of another, and asking which one."""

from jobinfo.duplicates import description_words, similarity, title_key

SIMILAR_HINT = 0.5  # show "possibly the same posting" at this much word overlap (same title only)


def _ranked(job: dict, candidates: list[dict]) -> list[tuple[float, dict]]:
    """(word overlap with this job, candidate), most similar first."""
    words = description_words(job["description"])
    return sorted(((similarity(words, description_words(o["description"])), o) for o in candidates),
                  key=lambda t: -t[0])


def similar_jobs(job: dict, pool: list[dict], threshold: float = SIMILAR_HINT) -> list[tuple[float, dict]]:
    """Jobs with the same title whose wording overlaps this one's."""
    key = title_key(job["title"])
    same_title = [o for o in pool if o["job_url"] != job["job_url"] and title_key(o["title"]) == key]
    return [t for t in _ranked(job, same_title) if t[0] >= threshold]


def describe_match(score: float, o: dict) -> str:
    rated = f", you rated it {o['rating']:g}" if o.get("rating") is not None else ""
    marked = ", already marked duplicate" if o.get("status") == "duplicate" else ""
    return (f"{o['title'][:40]} - {o['company'][:25]} | {(o['location'] or '')[:25]} | "
            f"{round(score * 100)}% same wording | seen {(o.get('scraped_at') or '')[:10]}{rated}{marked}")


def ask_original(job: dict, pool: list[dict], ask, show) -> dict | None:
    """After x: which job is this a copy of? Offers the closest matches by wording (any title, any age);
    you can also search by words from the title, company or city, or press Enter if you don't remember."""
    others = [o for o in pool if o["job_url"] != job["job_url"]]
    ranked = [t for t in _ranked(job, others) if t[0] >= 0.25][:5]
    for _ in range(3):
        if ranked:
            show("Which job is it a copy of? Closest matches by wording:")
            for n, (score, o) in enumerate(ranked, start=1):
                show(f"  {n}) {describe_match(score, o)}")
        else:
            show("No close matches by wording.")
        raw = ask("Number to pick, words to search (title / company / city), or Enter if you don't remember: ").strip()
        if not raw:
            return None
        if raw.isdigit() and 1 <= int(raw) <= len(ranked):
            return ranked[int(raw) - 1][1]
        terms = raw.lower().split()
        hits = [o for o in others if all(t in f"{o['title']} {o['company']} {o['location']}".lower() for t in terms)]
        if hits:
            ranked = _ranked(job, hits)[:8]
        else:
            show("  Nothing matches those words.")
    return None
