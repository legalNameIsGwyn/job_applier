"""The scoring and tailoring prompts a new profile starts with."""

_SCORING = """You are a hiring manager reviewing applications for [[LEVEL]] [[FIELD]] positions.
I have my resume and a job posting.

Resume summary (extracted facts ONLY - do NOT invent experience):
- Name: {name}
- Location: {location}
- Skills from resume: {skills}
- Experience ({n_roles} roles):
{experience_lines}

[[IMPORTANT]] Rate it 0 if it requires any clearance level or does not accept green card holders.

Job title: {job_title}
Company: {company}
Location: {job_location}
Description: {description}

Rate your match on a scale of 1-10. Provide:
- A numeric score (1-10)[[SCORE_NOTE]]
- Which skills from my resume match this job (list them)
- Any significant gaps I have compared to the job requirements

Respond with JSON only, using exactly these keys:
{{"match_score": <number 0-10>, "matched_skills": ["..."], "gaps": ["..."]}}"""
_TAILOR = """You are helping tailor an [[LEVEL]] [[FIELD]] resume to one job.

RESUME DATA:
{resume_facts}

JOB: {job_title} at {company}
{description}

{truth_rules}
{years_rule}
Return JSON with:
- "summary": 4 to 6 short sentences, 70 to 120 words, no list and no bullet points. This paragraph replaces the resume's Skills section, so it must be easy for an ATS to match. Start with the job title "{job_title}" and my degree. Name EVERY one of these skills, each inside a sentence and in the posting's exact wording: {keywords}. Tie each skill to a real role or project where you can. Plain words, no "I", no em dashes and no buzzwords (leverage, passionate, dynamic, robust).
- "project_names": up to {max_projects} project names copied EXACTLY from the resume, most relevant first."""


def make_prompts(field: str, level: str) -> dict:
    """The scoring and tailoring prompts for a field. [[MARKERS]] are used instead of {} so the prompts'
    own {placeholders} survive."""
    entry = level == "entry-level"
    important = (f"IMPORTANT: This is an ENTRY-LEVEL {field} job search. Your match score should reflect whether my "
                 "skills and ANY actual experience make me suitable for junior/entry-level roles, not senior positions. "
                 "My Associate/Junior level roles count as entry-level experience. Do NOT heavily penalize gaps if I "
                 f"have relevant foundational skills for {field} work." if entry else
                 f"IMPORTANT: This is a MID-LEVEL {field} job search. Your match score should reflect whether my "
                 "skills and actual experience make me suitable for mid-level roles, not senior or lead positions.")
    note_text = ": Associate/Junior roles qualify you even at score 5" if entry else ""
    scoring = (_SCORING.replace("[[IMPORTANT]]", important).replace("[[SCORE_NOTE]]", note_text)
               .replace("[[LEVEL]]", level).replace("[[FIELD]]", field))
    tailor = _TAILOR.replace("[[LEVEL]]", level).replace("[[FIELD]]", field)
    return {"SCORING_PROMPT": scoring, "TAILOR_PROMPT": tailor}
