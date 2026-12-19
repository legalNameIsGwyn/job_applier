"""Which parts of your resume to emphasize for a job: the summary's wording and the projects.

The summary also replaces the Skills section, so it names every skill of yours the posting asks for.
The model only chooses and words things; everything it picks is checked against resume.json, and anything
invented is dropped.
"""

from config.settings import DESCRIPTION_CHARS_WRITING, JOB_FIELD, JOB_LEVEL, MAX_PROJECTS, TAILOR_MAX_SKILLS
from config.writing_style import SUMMARY_BRIDGE_RULE, SUMMARY_SKILLS_SENTENCE, SUMMARY_YEARS_RULE, TAILOR_PROMPT, TRUTH_RULES
from documents.style_checks import clean_style, slop_flags, unsupported_numbers
from filtering.years_of_experience import years_shortfall
from llm import ollama_client
from llm.prompt_template import fill_prompt
from scoring.keyword_score import matched_skills
from scoring.resume_loader import resume_facts

TAILOR_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "project_names": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "project_names"],
}

FALLBACK_SKILLS = 8  # skills named when the posting mentions none of yours


def _pick(valid: list[str], requested: list, limit: int | None = None) -> list[str]:
    """Keep only requested items that really exist in `valid` (case-insensitive), deduplicated."""
    canon = {v.lower(): v for v in valid}
    out: list[str] = []
    for item in requested or []:
        name = canon.get(str(item).strip().lower())
        if name and name not in out:
            out.append(name)
    return out[:limit] if limit else out


def _join(items: list[str]) -> str:
    """'A', 'A and B', 'A, B and C'."""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _with_keywords(summary: str, keywords: list[str]) -> str:
    """Add one closing sentence naming any keyword the summary leaves out, so the ATS still finds it."""
    named = set(matched_skills(summary, keywords))
    missing = [k for k in keywords if k not in named]
    if not missing:
        return summary
    summary = summary.rstrip()
    if summary and summary[-1] not in ".!?":
        summary += "."
    return f"{summary} {SUMMARY_SKILLS_SENTENCE.format(skills=_join(missing))}".strip()


def tailor_resume(job: dict, resume: dict, mode: str = "standard", bridges: list | None = None) -> dict:
    """Ask the model how to word the summary and which projects to show for this job, then validate its choices.

    boilerplate mode skips the model: your summary as written, plus the matching skills, and your first projects.
    """
    job_text = f"{job['title']}\n{job.get('description') or ''}"
    keyword_hits = matched_skills(job_text, resume.get("skills", []))
    keywords = keyword_hits or resume.get("skills", [])[:FALLBACK_SKILLS]
    original = _with_keywords(resume.get("summary", ""), keywords)

    if mode == "boilerplate":
        return {"summary": original, "keywords": keywords, "summary_fallback": False,
                "project_names": [p["name"] for p in resume.get("projects", [])][:MAX_PROJECTS]}

    prompt = fill_prompt(
        "TAILOR_PROMPT", TAILOR_PROMPT,
        resume_facts=resume_facts(resume), job_title=job["title"], company=job["company"],
        description=(job.get("description") or "")[:DESCRIPTION_CHARS_WRITING],
        truth_rules=TRUTH_RULES, keywords=", ".join(keywords), max_projects=MAX_PROJECTS,
        field=JOB_FIELD, level=JOB_LEVEL,
        max_skills=TAILOR_MAX_SKILLS,  # only read by older profile prompts
        years_rule=fill_prompt("SUMMARY_YEARS_RULE", SUMMARY_YEARS_RULE) if years_shortfall(job.get("description")) else "",
    )

    if mode == "bridge" and bridges:
        prompt += "\n\n" + fill_prompt("SUMMARY_BRIDGE_RULE", SUMMARY_BRIDGE_RULE, bridge=bridges[0]["line"])

    raw = ollama_client.ask_json(prompt, TAILOR_SCHEMA)

    summary = clean_style(str(raw.get("summary", "")))
    allowed = resume_facts(resume) + " " + job_text
    fallback = not (200 <= len(summary) <= 900) or bool(unsupported_numbers(summary, allowed)) or bool(slop_flags(summary))
    summary = original if fallback else _with_keywords(summary, keywords)  # the original is always safe

    project_names = _pick([p["name"] for p in resume.get("projects", [])], raw.get("project_names"), MAX_PROJECTS)

    # Top up to MAX_PROJECTS with the projects whose tech overlaps the posting's keywords most
    def overlap(p: dict) -> int:
        return len(set(p.get("skills", [])) & set(keyword_hits))

    for p in sorted(resume.get("projects", []), key=overlap, reverse=True):
        if len(project_names) >= MAX_PROJECTS:
            break
        if p["name"] not in project_names:
            project_names.append(p["name"])

    return {"summary": summary, "keywords": keywords, "summary_fallback": fallback, "project_names": project_names}
