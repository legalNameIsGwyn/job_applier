"""The questions of a parked job and your answers to them. Knows nothing about Discord (remote/discord_app.py shows them)."""

import hashlib
import json
from collections import Counter
from pathlib import Path

from applying.answers.education import unclear_date
from applying.answers.learned import load_learned, remember
from applying.answers.matching import fit, question_key
from applying.report import is_doubt
from config.apply_settings import LEARNED_ANSWERS_FILE
from config.settings import DB_PATH
from db.remote import save_given

BOX_CHOICES = ["Yes", "No"]   # a required box: tick it, or leave it for yourself


def version(job: dict) -> str:
    """Changes when the job is parked again, so buttons of an older message can't answer newer questions."""
    text = json.dumps([job["tries"], job["reason"], job["questions"]], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def _for_every_job(item: dict) -> bool:
    """A plain question, whose answer also serves other jobs. A draft, a box or a job's dates belong to this one only."""
    return item["kind"] != "checkbox" and not item.get("nth") and not item.get("draft") and not unclear_date(item["label"], None)


def questions(job: dict, learned_file: Path = LEARNED_ANSWERS_FILE) -> list[dict]:
    """The job's questions, each with "choices" (what you can pick), "answer" (yours so far, or None) and "here" (False =
    it can't be answered from Discord: a file, a legal statement, or a question that is on the form twice).
    "doubt" = a remark of the answer review: nothing to answer, you see it again before you approve."""
    learned = load_learned(Path(learned_file))
    times = Counter(question_key(q.get("label", ""), q.get("nth")) for q in job["questions"])
    found = []
    for q in job["questions"]:
        key, kind = question_key(q.get("label", ""), q.get("nth")), q.get("kind", "note")
        here = kind != "note" and bool(key) and times[key] == 1
        item = {**q, "key": key, "kind": kind, "here": here, "doubt": kind == "note" and is_doubt(q.get("why") or ""), "choices": BOX_CHOICES if kind == "checkbox" else q.get("options") or []}
        item["answer"] = job["given"].get(key) if here else None
        if here and item["answer"] is None and key in learned and _for_every_job(item):
            item["answer"] = fit(learned[key], kind, item["choices"])   # you answered the same question for another job
        found.append(item)
    return found


def next_open(items: list[dict], after: int = -1) -> int | None:
    """The next question without an answer, going round to the start. None = every one you can answer here is answered."""
    order = [*range(after + 1, len(items)), *range(0, after + 1)]
    return next((n for n in order if items[n]["here"] and items[n]["answer"] is None), None)


def save_answer(job: dict, item: dict, text: str, learned_file: Path = LEARNED_ANSWERS_FILE, db_path=DB_PATH) -> str | None:
    """Save your answer and return it as the form will get it. None = it isn't one of the question's choices (nothing is saved).
    A plain question is also remembered for other jobs, like one you answer in the terminal."""
    text = (text or "").strip()
    kind = "select" if item["kind"] == "checkbox" else item["kind"]
    value = fit(text, kind, item["choices"]) if text and item["here"] else None
    if value is None:
        return None
    save_given(job["id"], item["key"], value, db_path)
    if _for_every_job(item):
        remember(Path(learned_file), item["key"], value)
    return value


def has_open(job: dict, learned_file: Path | None = None) -> bool:
    return next_open(questions(job) if learned_file is None else questions(job, learned_file)) is not None


def can_draft(item: dict) -> bool:
    """A question you type the answer to."""
    return item["here"] and item["kind"] in ("text", "textarea") and not can_pick(item)


def can_pick(item: dict) -> bool:
    """Its choices fit in a Discord menu (at most 25)."""
    return 0 < len(item["choices"]) <= 25
