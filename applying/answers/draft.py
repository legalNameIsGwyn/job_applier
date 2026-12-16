"""Answers to long questions, drafted by the local model from your resume and then checked for invented claims."""

from config.apply_settings import DRAFT_SELF_CHECK, FREE_TEXT_MAX_WORDS
from config.settings import DESCRIPTION_CHARS_WRITING
from config.writing_style import STYLE_RULES, TRUTH_RULES
from documents.style_checks import clean_style
from llm.ollama_client import ask_json
from runtime import run_log
from scoring.resume_loader import resume_facts
from views import ui


def draft_answer(question: str, resume: dict, job: dict) -> str | None:
    """Draft a short first-person answer from the resume and the posting. You review it."""
    run_log.log("MODEL", "draft answer", question=" ".join(question.split())[:120])

    prompt = (
        f"Answer this job application question as {resume.get('name', 'the applicant')}.\n\n"
        f"QUESTION: {question}\n\n"
        f"JOB: {job.get('title', '')} at {job.get('company', '')}\n"
        f"{(job.get('description') or '')[:DESCRIPTION_CHARS_WRITING]}\n\n"
        f"RESUME FACTS (the only facts you may use):\n{resume_facts(resume)}\n\n"
        f"{TRUTH_RULES}\n\n{STYLE_RULES}\n\n"
        f"Write {FREE_TEXT_MAX_WORDS} words or fewer, in first person, as plain prose. "
        "No greeting, no sign-off. If the resume gives no honest answer, say so in one short sentence "
        'instead of inventing one. Reply as JSON: {"answer": "..."}'
    )
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
    try:
        text = clean_style(str(ask_json(prompt, schema).get("answer", "")).strip())
    except Exception as e:
        run_log.log("ERROR", "draft failed", message=str(e))
        ui.show(f"  (the model could not draft an answer: {e})")
        return None
    if DRAFT_SELF_CHECK and text:
        text = verify_draft(question, text, resume_facts(resume), ask_json)
    words = (text or "").split()
    return " ".join(words[:FREE_TEXT_MAX_WORDS]) if words else None


def verify_draft(question: str, draft: str, facts: str, ask_model) -> str | None:
    """Second pass: the model lists claims in the draft that the resume doesn't support and rewrites it
    without them. Returns the draft if nothing is unsupported, the corrected text if it was fixed, or None
    (so you are asked instead) if nothing honest is left or the check itself failed."""
    prompt = (
        "You are checking a draft answer to a job application question for invented claims.\n\n"
        f"QUESTION: {question}\n\nDRAFT ANSWER:\n{draft}\n\n"
        f"RESUME FACTS (the only true facts about the applicant):\n{facts}\n\n"
        "Go through the draft claim by claim. A claim is unsupported unless the resume facts above state it "
        "directly: duties, tools, skills, industries, employers, numbers and experience all count. Do not "
        "accept a claim because it fits the job or sounds plausible.\n"
        '- "unsupported": every unsupported claim, quoted briefly (empty list if there are none).\n'
        '- "corrected": the answer rewritten in first person using only supported facts, plain prose, no '
        "greeting or sign-off. If the resume gives no honest answer to the question, use an empty string.\n"
        'Reply as JSON: {"unsupported": ["..."], "corrected": "..."}'
    )
    schema = {"type": "object",
              "properties": {"unsupported": {"type": "array", "items": {"type": "string"}},
                             "corrected": {"type": "string"}},
              "required": ["unsupported", "corrected"]}
    try:
        result = ask_model(prompt, schema)
        unsupported = [str(c) for c in result.get("unsupported") or [] if str(c).strip()]
        corrected = str(result.get("corrected", "")).strip()
    except Exception as e:
        run_log.log("ERROR", "draft self-check failed", message=str(e))
        ui.show(f"  (could not check the draft against your resume: {e}; not using it)")
        return None
    if not unsupported:
        return draft
    run_log.log("MODEL", "self-check removed claims", count=len(unsupported))
    ui.show(f"  (self-check removed {len(unsupported)} claim(s) your resume doesn't support)")
    return corrected or None
