"""An answer to one long question, drafted by the local model from your resume and the posting. You read it before you send it."""

from applying.answers.draft import draft_answer
from config.apply_settings import FREE_TEXT_MAX_WORDS
from scoring.resume_loader import load_resume

TRIES = 3   # the check for invented claims can reject a whole draft, and the next one is different
LETTERS_PER_WORD = 7


def draft(question: str, job: dict, longest: int | None, say) -> dict:
    """{"text"}. Raises ValueError when there is no honest answer. longest: the most characters the box takes."""
    say(f"Drafting an answer to: {' '.join(question.split())[:80]}")
    load_resume.cache_clear()   # an edit of resume.json counts at once
    words = min(FREE_TEXT_MAX_WORDS, max(5, longest // LETTERS_PER_WORD)) if longest else FREE_TEXT_MAX_WORDS
    for _ in range(TRIES):
        text = draft_answer(question, load_resume(), job, max_words=words)
        if text and (not longest or len(text) <= longest):
            return dict(text=text)
    raise ValueError("the model had no answer that your resume backs up, or it couldn't be reached")
