"""The cover letter's body, written by the model and checked for AI phrasing, placeholders and invented numbers."""

import re

from config.settings import DESCRIPTION_CHARS_WRITING
from config.writing_style import (
    BOILERPLATE_LETTER_PROMPT, LETTER_AUTHORIZATION_RULE, LETTER_AVAILABILITY_CLAUSE, LETTER_BRIDGE_RULE,
    LETTER_KEYWORD_RULE, LETTER_MIN_WORDS, LETTER_PROMPT, LETTER_STRUCTURE, LETTER_WARN_WORDS, LETTER_YEARS_RULE,
    STYLE_RULES,
    TRUTH_RULES,
)
from documents.style_checks import clean_style, slop_flags, unsupported_numbers
from filtering.years_of_experience import years_shortfall
from llm import ollama_client
from llm.prompt_template import fill_prompt
from scoring.keyword_score import matched_skills
from scoring.resume_loader import resume_facts

LETTER_PARAGRAPHS = 2  # the body always has exactly this many paragraphs
LETTER_KEYWORDS = 3    # job keywords the letter weaves in; the resume carries the rest

# Where a sentence ends: before a capital letter, and not after "Corp.", "U.S." or "Mr.".
_ABBREVIATIONS = ("Corp", "Inc", "Ltd", "Co", "Bros", "St", "Mr", "Mrs", "Ms", "Dr", "Jr", "Sr", "Dept", "No", "vs", "e.g", "i.e", "[A-Z]")
SENTENCE_END = re.compile("".join(rf"(?<!\b{a}\.)" for a in _ABBREVIATIONS) + r"(?<=[.!?])\s+(?=[A-Z\"'\u201c])")

LETTER_SCHEMA = {
    "type": "object",
    "properties": {"paragraphs": {"type": "array", "items": {"type": "string"}}},
    "required": ["paragraphs"],
}


def _parse_letter(raw: dict) -> list[str]:
    """Clean the model's letter: split it into paragraphs, drop greetings/sign-offs, reject placeholders.

    Small models sometimes return the whole letter as one string, put line breaks inside one array
    item, or use a different key, so all of those are accepted.
    """
    items = raw.get("paragraphs")
    if items is None:
        items = next((raw[k] for k in ("paragraph", "letter", "cover_letter", "body", "text") if k in raw), [])
    if isinstance(items, str):
        items = [items]
    pieces = []
    for item in items or []:
        pieces.extend(re.split(r"\n+", str(item)))  # clean_style would otherwise merge the line breaks

    paragraphs = []
    for p in pieces:
        p = clean_style(p)
        if p and not re.match(r"(dear|sincerely|best regards|regards)\b", p, re.I):
            paragraphs.append(p)

    if len(paragraphs) == 1 and len(paragraphs[0].split()) >= 60:  # one block: cut it in two
        sentences = SENTENCE_END.split(paragraphs[0])
        if len(sentences) >= 2:
            half = -(-len(sentences) // 2)
            paragraphs = [" ".join(sentences[:half]), " ".join(sentences[half:])]
    if len(paragraphs) > LETTER_PARAGRAPHS:  # too many: fold the extras into the last paragraph
        paragraphs = paragraphs[:LETTER_PARAGRAPHS - 1] + [" ".join(paragraphs[LETTER_PARAGRAPHS - 1:])]

    if len(paragraphs) < 2:
        seen = " ".join(str(raw)[:200].split())
        raise ValueError(f"model returned no usable cover letter paragraphs (it sent: {seen})")
    if re.search(r"\[[^\]]+\]", " ".join(paragraphs)):
        raise ValueError("cover letter contained a [placeholder]")
    return paragraphs


def write_cover_letter(job: dict, resume: dict, mode: str = "standard",
                       bridges: list | None = None) -> tuple[list[str], list[str]]:
    """Return (body paragraphs, warnings). Greeting and sign-off are added in code.

    bridge adds your bridge lines to the prompt; boilerplate writes a short general letter from the resume alone.
    """

    job_text = f"{job['title']}\n{job.get('description') or ''}"
    keywords = matched_skills(job_text, resume.get("skills", []))[:LETTER_KEYWORDS]
    keyword_rule = fill_prompt("LETTER_KEYWORD_RULE", LETTER_KEYWORD_RULE, keywords=", ".join(keywords)) if keywords else ""
    auth = resume.get("work_authorization")

    availability_clause = (
        fill_prompt("LETTER_AVAILABILITY_CLAUSE", LETTER_AVAILABILITY_CLAUSE, availability=resume["availability"].lower())
        if resume.get("availability") else ""
    )
    authorization_rule = (
        fill_prompt("LETTER_AUTHORIZATION_RULE", LETTER_AUTHORIZATION_RULE,
              work_authorization=auth, availability_clause=availability_clause)
        if auth else ""
    )
    short = years_shortfall(job.get("description"))
    years_rule = fill_prompt("LETTER_YEARS_RULE", LETTER_YEARS_RULE, asked=short[0], have=f"{short[1]:g}") if short else ""
    
    prompt = fill_prompt(
        "LETTER_PROMPT", LETTER_PROMPT,
        name=resume["name"], resume_facts=resume_facts(resume), job_title=job["title"], company=job["company"],
        job_location=job.get("location", ""), description=(job.get("description") or "")[:DESCRIPTION_CHARS_WRITING],
        truth_rules=TRUTH_RULES, letter_structure=LETTER_STRUCTURE, keyword_rule=keyword_rule,
        authorization_rule=authorization_rule, style_rules=STYLE_RULES, years_rule=years_rule,
    )

    if mode == "boilerplate":
        auth_line = (f"- In paragraph 2, say in one short sentence that I am a {auth}{availability_clause}.\n"
                     if auth else "")
        prompt = fill_prompt(
            "BOILERPLATE_LETTER_PROMPT", BOILERPLATE_LETTER_PROMPT,
            name=resume["name"], resume_facts=resume_facts(resume), job_title=job["title"], company=job["company"],
            truth_rules=TRUTH_RULES, authorization_line=auth_line, style_rules=STYLE_RULES,
        )
    elif mode == "bridge" and bridges:
        prompt += "\n\n" + fill_prompt("LETTER_BRIDGE_RULE", LETTER_BRIDGE_RULE,
                                  bridge_lines="\n".join(f"- {b['line']}" for b in bridges))

    try:
        paragraphs = _parse_letter(ollama_client.ask_json(prompt, LETTER_SCHEMA))
    except ValueError:  # unusable shape: ask once more, spelling out the format
        paragraphs = _parse_letter(ollama_client.ask_json(
            prompt + f'\n\nReturn JSON with a "paragraphs" array holding exactly {LETTER_PARAGRAPHS} separate strings, '
                     "one per paragraph.", LETTER_SCHEMA))

    # If the draft still sounds like AI, ask once more, naming exactly what to remove.
    flags = slop_flags(" ".join(paragraphs))
    if flags:
        retry = ollama_client.ask_json(
            prompt + "\n\nYour previous draft used these patterns, so rewrite it without them: " + "; ".join(flags),
            LETTER_SCHEMA,
        )
        try:
            second = _parse_letter(retry)
            if len(slop_flags(" ".join(second))) < len(flags):
                paragraphs = second
        except ValueError:
            pass  # keep the first draft

    text = " ".join(paragraphs)
    warnings = []
    leftover = slop_flags(text)

    if leftover:
        warnings.append("Cover letter may still sound like AI writing (" + "; ".join(leftover) + "). Consider rewording.")

    allowed = resume_facts(resume, extras=True) + " " + job["title"] + " " + (job.get("description") or "")
    bad = unsupported_numbers(text, allowed)

    if bad:
        warnings.append(f"Cover letter mentions numbers not found in your resume or the job post: {', '.join(bad)}. Verify or remove.")
    words = len(text.split())
    if words > LETTER_WARN_WORDS:
        warnings.append(f"Cover letter is {words} words, longer than expected; consider trimming.")
    elif words < LETTER_MIN_WORDS:
        warnings.append(f"Cover letter is only {words} words; consider adding a concrete example.")
    return paragraphs, warnings
