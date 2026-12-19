"""Answers to long questions, drafted by the local model from your resume and then checked for invented claims."""

import re

from applying.answers.matching import normalize
from config.apply_settings import DRAFT_SELF_CHECK, FREE_TEXT_MAX_WORDS
from config.settings import DESCRIPTION_CHARS_WRITING
from config.writing_style import STYLE_RULES, TRUTH_RULES
from documents.style_checks import clean_style
from llm.ollama_client import ask_json
from runtime import run_log
from scoring.resume_loader import resume_facts
from views import ui


def draft_answer(question: str, resume: dict, job: dict, note: str = "", before: str = "", max_words: int = FREE_TEXT_MAX_WORDS) -> str | None:
    """Draft a short first-person answer from the resume and the posting. You review it.
    note: what you want in it; what you say about yourself there counts as true. before: the draft you didn't want."""
    facts = resume_facts(resume)
    run_log.log("MODEL", "draft answer", question=" ".join(question.split())[:120])

    prompt = (
        f"Answer this job application question as {resume.get('name', 'the applicant')}.\n\n"
        f"QUESTION: {question}\n\n"
        f"JOB: {job.get('title', '')} at {job.get('company', '')}\n"
        f"{(job.get('description') or '')[:DESCRIPTION_CHARS_WRITING]}\n\n"
        f"RESUME FACTS (the only facts you may use{', with the note below' if note else ''}):\n{facts}\n\n"
        + (f"The applicant did not want this earlier draft. Write a clearly different one:\n{before}\n\n" if before else "") +
        f"{TRUTH_RULES}\n\n{STYLE_RULES}\n\n"
        f"Write {max_words} words or fewer, in first person, as plain prose. "
        + (f"THE APPLICANT'S NOTE FOR THIS ANSWER: {note}\n"
           "Do what the note asks. What it says about the applicant is true: put it in the answer, in the note's own terms, "
           "without making it bigger than the note does. " if note else "") +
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
        text = verify_draft(question, text, facts, ask_json, note)
    return _short((text or "").strip(), max_words)


SMALL_WORDS = set("a an the i me my mine you your we our it its this that these those is am are was were be been being have has had do does did and or but so "
                  "as at by for from in into of on to with about mention say add include please also".split())
NUMBER = re.compile(r"\d|^(two|three|four|five|six|seven|eight|nine|ten|twelve|dozens?|hundreds?|many|several)$")


SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'])")   # not after "Corp. and"


def _short(text: str, max_words: int) -> str | None:
    """At most max_words, in whole sentences when the first one fits."""
    if len(text.split()) <= max_words:
        return text or None
    kept = ""
    for sentence in SENTENCE_END.split(text):
        if len(f"{kept} {sentence}".split()) > max_words:
            break
        kept = f"{kept} {sentence}".strip()
    return kept or " ".join(text.split()[:max_words])


def _key_words(text: str) -> set[str]:
    return {w for w in normalize(text).split() if w not in SMALL_WORDS}


def _from_note(claim: str, note: str) -> bool:
    """You said it yourself: most of the claim's words are in your note, and every number in it is."""
    said, told = _key_words(claim), _key_words(note)
    return bool(said) and len(said & told) / len(said) >= 0.6 and not {w for w in said - told if NUMBER.search(w)}


def _without(draft: str, unsupported: list[str]) -> str:
    """The draft without the sentences that hold an unsupported claim. "" when a claim can't be found in it: then nobody knows
    which sentence is wrong."""
    sentences = SENTENCE_END.split(draft.strip())
    plain = [normalize(s) for s in sentences]
    wrong = set()
    for claim in unsupported:
        words = normalize(claim)
        hits = {i for i, s in enumerate(plain) if words and s and (words in s or s in words)}
        if not hits:
            return ""
        wrong |= hits
    for i, s in enumerate(sentences):
        if i - 1 in wrong and re.match(r"(this|that|these|those|it|they|such)\b", s, re.IGNORECASE):   # it leans on the one that goes
            wrong.add(i)
    return " ".join(s for i, s in enumerate(sentences) if i not in wrong)


def verify_draft(question: str, draft: str, facts: str, ask_model, note: str = "") -> str | None:
    """Second pass: the model lists claims in the draft that the resume doesn't support and rewrites it
    without them. Returns the draft if nothing is unsupported, the corrected text if it was fixed, or None
    (so you are asked instead) if nothing honest is left or the check itself failed."""
    prompt = (
        "You are checking a draft answer to a job application question for invented claims.\n\n"
        f"QUESTION: {question}\n\nDRAFT ANSWER:\n{draft}\n\n"
        f"RESUME FACTS (the only true facts about the applicant):\n{facts}\n\n"
        + (f"THE APPLICANT'S OWN NOTE (just as true as the resume facts; a claim the note states is supported, keep it):\n{note}\n\n" if note else "") +
        "Go through the draft claim by claim. A claim is unsupported unless the facts above state it "
        "directly: duties, tools, skills, industries, employers, numbers and experience all count. Do not "
        "accept a claim because it fits the job or sounds plausible.\n"
        '- "unsupported": every unsupported claim, quoted briefly (empty list if there are none).\n'
        '- "corrected": the answer rewritten in first person using only supported facts, plain prose, no '
        "greeting or sign-off. Keep every supported sentence. Only if nothing supported is left, use an empty string.\n"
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
    unsupported = [c for c in unsupported if not _from_note(c, note)]   # the small model objects to your note whatever it is told
    if not unsupported:
        return draft
    run_log.log("MODEL", "self-check removed claims", count=len(unsupported))
    ui.show(f"  (self-check removed {len(unsupported)} claim(s) your resume doesn't support)")
    trimmed = _without(draft, unsupported)   # it can name a claim and still hand back nothing
    from_you = _key_words(note) & _key_words(draft)
    if trimmed and len(from_you & _key_words(corrected)) < len(from_you & _key_words(trimmed)):
        return trimmed   # the corrected text lost what you asked for
    return corrected or trimmed or None
