"""Decides what to put in each form field.

Order for every question:
  1. legal attestations (config/answers.py NEVER_ANSWER)  -> left for you
  2. rules in config/answers.py                            -> filled from resume.json
  3. answers you typed before (learned_answers.json)
  4. long REQUIRED free-text questions                     -> drafted by the local model (you review)
  5. anything else that is REQUIRED                        -> the job is parked (a normal run) or you are asked in
                                                              the terminal and it is remembered (--url, --parked)
  Optional fields only get 2 and 3 (and none of it when ANSWER_OPTIONAL_FIELDS is off): never asked, never drafted.
"""

import json
import os
import re
from pathlib import Path

from applying.blocked import Blocked, UNKNOWN_QUESTION
from runtime.run_mode import parking_enabled
from config.answers import ANSWER_RULES, NEVER_ANSWER
from config.apply_settings import (
    ANSWER_OPTIONAL_FIELDS, ASK_ABOUT_UNKNOWN, DRAFT_FREE_TEXT, DRAFT_SELF_CHECK, FREE_TEXT_MAX_WORDS, LEARNED_ANSWERS_FILE,
)
from config.settings import DESCRIPTION_CHARS_WRITING
from console.colors import paint
from console.layout import INDENT
import config.apply_settings as _cfg
from runtime.run_mode import full_auto
from applying.notify import notify, ping
from runtime import run_log
from runtime.ask import has_terminal, timed_input


STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
    "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}

CHOICE_KINDS = {"select", "radio", "combobox"}
DECLINE_RE = re.compile(
    r"decline|prefer not|do not wish|don.?t wish|not to (say|answer|disclose|identify|specify)|choose not|rather not|(do not|don.?t) want to (answer|say|disclose|identify)",
    re.IGNORECASE,
)


# ------------------------------------------------------------------------ small helpers


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


def pick_option(answer: str, options: list[str]) -> str | None:
    """The option that best matches `answer` ("Yes" matches "Yes, I am authorized"), or None."""
    a = _norm(answer)
    if not a:
        return None
    normed = [(o, _norm(o)) for o in options]
    for o, n in normed:
        if n == a:
            return o
    for o, n in normed:
        if n.startswith(a + " ") or a.startswith(n + " "):
            return o
    if len(a) >= 4:
        for o, n in normed:
            if re.search(rf"\b{re.escape(a)}\b", n):
                return o
    return None


def pick_decline(options: list[str]) -> str | None:
    return next((o for o in options if DECLINE_RE.search(o)), None)


def label_key(label: str) -> str:
    return _norm(label)


def resume_values(resume: dict) -> dict:
    """Placeholders available to the answers in config/answers.py."""
    contact = resume.get("contact", {})
    experience = resume.get("experience") or [{}]
    recent = experience[0] if isinstance(experience[0], dict) else {}   # newest job first
    sid = resume.get("self_identification") or {}
    words = resume.get("name", "").split()
    digits = re.sub(r"\D", "", contact.get("phone", ""))
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    phone_national = f"{digits[:3]}-{digits[3:6]}-{digits[6:]}" if len(digits) == 10 else contact.get("phone", "")
    location = contact.get("location", "")
    parts = [part.strip() for part in location.split(",")]
    city, state = parts[0], (parts[1] if len(parts) > 1 else "")   # "Norfolk, VA, United States" -> VA

    def url(value: str, base: str) -> str:
        value = (value or "").strip()
        return value if not value or value.startswith("http") else f"{base}{value}"

    return {
        "first": words[0] if words else "",
        "last": words[-1] if words else "",
        "full": resume.get("name", ""),
        "legal_name": resume.get("legal_name") or resume.get("name", ""),
        "email": contact.get("email", ""),
        "phone": contact.get("phone", ""),
        "phone_national": phone_national,
        "location": location,
        "city": city,
        "state": state,
        "address": contact.get("address", ""),
        "zip": contact.get("zip", ""),
        "recent_title": recent.get("role", ""),
        "recent_employer": recent.get("company", ""),
        "linkedin_url": url(contact.get("linkedin", ""), "https://www.linkedin.com/in/"),
        "github_url": url(contact.get("github", ""), "https://github.com/"),
        "gitlab_url": url(contact.get("gitlab", ""), "https://gitlab.com/"),
        "availability": resume.get("availability", ""),
        "work_authorization": resume.get("work_authorization", ""),
        "gender": sid.get("gender", ""),
        "race_ethnicity": sid.get("race_ethnicity", ""),
        "veteran_status": sid.get("veteran_status", ""),
        "disability_status": sid.get("disability_status", ""),
        "nationality": sid.get("nationality", ""),
        "sexual_orientation": sid.get("sexual_orientation", ""),
        "transgender": sid.get("transgender", ""),
    }


# ----------------------------------------------------------------------------- the answerer


class Answerer:
    """Answers form questions for one job. `ask` is input() by default (a stand-in in tests)."""

    def __init__(self, resume: dict, job: dict, ask=input, learned_file=LEARNED_ANSWERS_FILE,
                 ask_unknown: bool = ASK_ABOUT_UNKNOWN, draft_free_text: bool = DRAFT_FREE_TEXT,
                 drafter=None, answer_optional: bool = ANSWER_OPTIONAL_FIELDS):
        self.resume = resume
        self.job = job
        self.values = resume_values(resume)
        self.ask = ask
        self.learned_file = Path(learned_file)
        self.ask_unknown = ask_unknown
        self.draft_free_text = draft_free_text
        self.answer_optional = answer_optional
        self.drafter = drafter or self._draft_with_model
        try:
            self.learned = json.loads(self.learned_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.learned = {}

    # -- public

    def answer(self, field: dict) -> tuple[str | None, str]:
        """(value, source) for one field. value None = left for you; "" = deliberately blank.

        field: {"label", "kind", "options", "required"}   (no "required" key = treated as required)
        source: rule | learned | draft | asked | blank | never | skipped | unknown
        Raises Blocked when a required question has no answer and parking is on (applying/blocked.py).
        """
        label, kind, options = field["label"], field["kind"], field.get("options") or []
        required = field.get("required", True)
        if re.search(NEVER_ANSWER, label, re.IGNORECASE):
            return None, "never"
        if not required and not self.answer_optional:
            return None, "skipped"      # ANSWER_OPTIONAL_FIELDS is off: optional fields stay blank

        for pattern, answer in ANSWER_RULES:
            if re.search(pattern, label, re.IGNORECASE):
                result = self._from_rule(answer, kind, options)
                if result is not None:
                    return result
                break  # the rule matched but its answer isn't one of this question's options

        key = label_key(label)
        if key in self.learned:
            value = self._fit(self.learned[key], kind, options)
            if value is not None:
                return value, "learned"

        if not required:
            return None, "unknown"      # optional and nothing answers it: left blank, never asked or drafted

        if kind == "textarea" and self.draft_free_text:
            text = self.drafter(label)
            if text:
                return text, "draft"

        if self.ask_unknown:
            if parking_enabled():
                # --full-auto: you may be at the terminal, so wait a while for an answer; otherwise park the job
                value = self._wait_for_answer(label, kind, options) if full_auto() else None
                if value is None:
                    raise Blocked(UNKNOWN_QUESTION, " ".join(label.split())[:120])
            else:
                ping()   # --url / --parked: a question is waiting for you
                value = self._ask_user(label, kind, options)
            if value is not None:
                self._remember(key, value)
                return value, "asked"
        return None, "unknown"

    # -- rules

    def _from_rule(self, answer, kind: str, options: list[str]):
        if answer == "@DECLINE":
            if kind in CHOICE_KINDS:
                choice = pick_decline(options)
                return (choice, "rule") if choice else None
            return "", "blank"
        candidates = answer if isinstance(answer, list) else [answer]
        for candidate in candidates:
            if candidate == "@DECLINE":   # allowed as the last candidate: "my value, else decline"
                return self._from_rule("@DECLINE", kind, options)
            try:
                text = candidate.format(**self.values)
            except (KeyError, IndexError, ValueError) as e:
                raise ValueError(
                    f"An answer in config/answers.py has a problem ({e!r}). "
                    f"Allowed placeholders: {', '.join('{' + k + '}' for k in self.values)}."
                ) from None
            if text == "":
                if len(candidates) > 1:
                    continue   # an unset placeholder in a list of candidates: try the next one
                return "", "blank"
            fitted = self._fit(text, kind, options)
            if fitted is not None:
                return fitted, "rule"
        return None

    @staticmethod
    def _fit(text: str, kind: str, options: list[str]) -> str | None:
        """For choice fields the answer must be one of the options; text fields take it as is."""
        if kind in CHOICE_KINDS and options:
            return pick_option(text, options) or (
                pick_option(STATES[text.upper()], options) if text.upper() in STATES else None)
        return text

    # -- asking you

    def _ask_user(self, label: str, kind: str, options: list[str], ask=None) -> str | None:

        ask = ask or self.ask
        print()
        print(INDENT + paint("? ", "gold", True) + paint(label, "white", True) + paint("   (no answer rule)", "gray"))
        if kind in CHOICE_KINDS and options:
            for i, option in enumerate(options, 1):
                print(INDENT + "  " + paint(f"{i:>2}.", "gray") + " " + option)
            reply = ask("    Number or text (Enter to skip): ").strip()
            if not reply:
                return None
            if reply.isdigit() and 1 <= int(reply) <= len(options):
                return options[int(reply) - 1]
            return pick_option(reply, options)
        reply = ask("    Your answer (Enter to skip): ").strip()
        return reply or None

    def _wait_for_answer(self, label: str, kind: str, options: list[str]) -> str | None:
        """--full-auto: ask in the terminal like _ask_user, but give up after QUESTION_WAIT_SECONDS.
        None = nobody answered (no terminal, the time ran out, a stop, or you pressed Enter to skip)."""
        seconds = float(getattr(_cfg, "QUESTION_WAIT_SECONDS", 300))
        question = " ".join(label.split())[:120]
        if seconds <= 0 or not has_terminal():
            run_log.log("ASK", "not asked", question=question, why="no terminal" if not has_terminal() else "wait is 0")
            return None
        notify(dict(state="question", title=self.job.get("title"), company=self.job.get("company"),
                    reason=f"needs your answer within {seconds / 60:g} min: {question}"))
        run_log.log("ASK", "waiting for you", question=question, seconds=seconds)
        value = self._ask_user(label, kind, options, ask=lambda prompt: timed_input(prompt, seconds) or "")
        run_log.log("ASK", "answered" if value else "no answer", question=question)
        return value

    def _remember(self, key: str, value: str) -> None:
        # Re-read the file first so answers saved by other windows aren't lost, then write atomically.
        try:
            current = json.loads(self.learned_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            current = {}
        current[key] = value
        self.learned = current
        try:
            tmp = self.learned_file.with_name(f"{self.learned_file.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(current, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.learned_file)
            run_log.log("ANSWER", "saved to learned answers", question=key)
        except OSError as e:
            print(f"  (could not save the answer: {e})")

    # -- drafting

    def _draft_with_model(self, question: str) -> str | None:
        """Draft a short first-person answer from the resume and the posting. You review it."""
        run_log.log("MODEL", "draft answer", question=" ".join(question.split())[:120])
        from documents.style_checks import clean_style
        from scoring.resume_loader import resume_facts
        from llm.ollama_client import ask_json
        from config.writing_style import STYLE_RULES, TRUTH_RULES

        prompt = (
            f"Answer this job application question as {self.resume.get('name', 'the applicant')}.\n\n"
            f"QUESTION: {question}\n\n"
            f"JOB: {self.job.get('title', '')} at {self.job.get('company', '')}\n"
            f"{(self.job.get('description') or '')[:DESCRIPTION_CHARS_WRITING]}\n\n"
            f"RESUME FACTS (the only facts you may use):\n{resume_facts(self.resume)}\n\n"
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
            print(f"  (the model could not draft an answer: {e})")
            return None
        if DRAFT_SELF_CHECK and text:
            text = self.verify_draft(question, text, resume_facts(self.resume), ask_json)
        words = (text or "").split()
        return " ".join(words[:FREE_TEXT_MAX_WORDS]) if words else None

    @staticmethod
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
            print(f"  (could not check the draft against your resume: {e}; not using it)")
            return None
        if not unsupported:
            return draft
        run_log.log("MODEL", "self-check removed claims", count=len(unsupported))
        print(f"  (self-check removed {len(unsupported)} claim(s) your resume doesn't support)")
        return corrected or None
