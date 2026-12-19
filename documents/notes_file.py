"""notes.txt, the page that goes with each application: the job link plus anything to double-check."""

from filtering.years_of_experience import years_shortfall
from scoring.compat_labels import compat_label, missing_label
from scoring.keyword_score import matched_skills, missing_terms


def notes_text(job: dict, resume: dict, mode: str, why: str, paragraphs: list[str], bridges: list[dict],
               warnings: list[str], summary_used: str = "") -> str:
    """notes.txt: the job and its link, which keywords match, the bridge lines used and what to double-check."""
    job_text = f"{job['title']}\n{job.get('description') or ''}"
    have = matched_skills(job_text, resume.get("skills", []))
    lacking = missing_terms(job_text, resume)
    letter_text = " ".join(paragraphs).lower()
    unused = [s for s in have[:6] if s.lower() not in letter_text]

    lines = [
        f"{job['title']} - {job['company']}",
        f"Location:    {job.get('location', '')}",
        f"Match score: {job.get('match_score', 'n/a')}",
        *([f"Compatibility: {compat_label(job)}"] if compat_label(job) else []),
        *([f"Missing requirements: {missing_label(job)}"] if missing_label(job) else []),
        f"Mode:        {mode} ({why})",
        *([f"Summary:     {summary_used}"] if summary_used else []),
        f"Apply here:  {job.get('job_url', '')}",
        *([f"Years gap:    posting asks {short[0]}+, you have about {short[1]:g}. The letter and resume summary "
           "lead with your skills and willingness to learn instead."] if (short := years_shortfall(job.get("description"))) else []),
        "",
        "Keyword match (the posting's terms vs your real skills):",
        f"- On your resume and in the posting: {', '.join(have) or 'none found'}",
        f"- In the posting but NOT on your resume: {', '.join(lacking) or 'none of the common terms'}",
        "  (only add these to your resume if you really have them)",
        *([f"- Posting skills your letter doesn't mention: {', '.join(unused)}"] if unused else []),
        "",
        *(["", "Bridge lines used (each ties something real to a requirement you lack; check it is true):",
        *[f"- {b['requirement']}: {b['line']}  [from: {b['source']}]" for b in bridges]] if bridges else []),
        "Review before sending:",
        "- Read the cover letter; the model can be wrong or generic.",
        *[f"- WARNING: {w}" for w in warnings],
    ]
    return "\n".join(lines) + "\n"
