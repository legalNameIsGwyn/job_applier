"""Which parts of your resume to emphasize for a job: the summary's wording, the order of the skills, the projects.

The model only chooses; everything it picks is checked against resume.json, and anything invented is dropped.
"""

from config.settings import DESCRIPTION_CHARS_WRITING, MAX_PROJECTS, TAILOR_MAX_SKILLS
from config.writing_style import SUMMARY_BRIDGE_RULE, SUMMARY_YEARS_RULE, TAILOR_PROMPT, TRUTH_RULES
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
        "relevant_skills": {"type": "array", "items": {"type": "string"}},
        "project_names": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "relevant_skills", "project_names"],
}


def _pick(valid: list[str], requested: list, limit: int | None = None) -> list[str]:
    """Keep only requested items that really exist in `valid` (case-insensitive), deduplicated."""
    canon = {v.lower(): v for v in valid}
    out: list[str] = []
    for item in requested or []:
        name = canon.get(str(item).strip().lower())
        if name and name not in out:
            out.append(name)
    return out[:limit] if limit else out


def tailor_resume(job: dict, resume: dict, mode: str = "standard", bridges: list | None = None) -> dict:
    """Ask the model how to emphasize the resume for this job, then validate its choices.

    boilerplate mode skips the model: your summary, skills and first projects exactly as written.
    """
    if mode == "boilerplate":
        return {"summary": resume.get("summary", ""), "skills": list(resume.get("skills", [])),
                "project_names": [p["name"] for p in resume.get("projects", [])][:MAX_PROJECTS]}
    
    prompt = fill_prompt(
        "TAILOR_PROMPT", TAILOR_PROMPT,
        resume_facts=resume_facts(resume), job_title=job["title"], company=job["company"],
        description=(job.get("description") or "")[:DESCRIPTION_CHARS_WRITING],
        truth_rules=TRUTH_RULES, max_skills=TAILOR_MAX_SKILLS, max_projects=MAX_PROJECTS,
        years_rule=fill_prompt("SUMMARY_YEARS_RULE", SUMMARY_YEARS_RULE) if years_shortfall(job.get("description")) else "",
    )

    if mode == "bridge" and bridges:
        prompt += "\n\n" + fill_prompt("SUMMARY_BRIDGE_RULE", SUMMARY_BRIDGE_RULE, bridge=bridges[0]["line"])

    raw = ollama_client.ask_json(prompt, TAILOR_SCHEMA)

    summary = clean_style(str(raw.get("summary", "")))
    allowed = resume_facts(resume) + " " + job["title"] + " " + (job.get("description") or "")
    if not (30 <= len(summary) <= 450) or unsupported_numbers(summary, allowed) or slop_flags(summary):
        summary = resume.get("summary", "")  # fall back to the original, always safe

    skills = _pick(resume.get("skills", []), raw.get("relevant_skills"), TAILOR_MAX_SKILLS)
    project_names = _pick([p["name"] for p in resume.get("projects", [])], raw.get("project_names"), MAX_PROJECTS)
    job_text = f"{job['title']}\n{job.get('description') or ''}"
    keyword_hits = matched_skills(job_text, resume.get("skills", []))

    # Top up to MAX_PROJECTS with the projects whose tech overlaps the posting's keywords most
    def overlap(p: dict) -> int:
        return len(set(p.get("skills", [])) & set(keyword_hits))

    for p in sorted(resume.get("projects", []), key=overlap, reverse=True):
        if len(project_names) >= MAX_PROJECTS:
            break
        if p["name"] not in project_names:
            project_names.append(p["name"])

    # Skill order: skills the posting itself mentions (exact keyword matches) first,
    # then the model's picks, then everything else. Every skill is kept.
    ordered: list[str] = []
    for s in keyword_hits + skills + resume.get("skills", []):
        if s not in ordered:
            ordered.append(s)
    return {"summary": summary, "skills": ordered, "project_names": project_names}
