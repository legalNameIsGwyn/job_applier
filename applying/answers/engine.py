"""Decides what to put in each form field.

Order for every question:
  1. legal attestations (config/answers.py NEVER_ANSWER)  -> left for you; then what you answered for this job from Discord
  2. your work history and the dates of your education, rules in config/answers.py    -> filled from resume.json
  3. answers you typed before (learned_answers.json)
  4. long REQUIRED free-text questions                     -> drafted by the local model (you review)
  5. anything else that is REQUIRED                        -> the job is parked (a normal run) or you are asked in
                                                              the terminal and it is remembered (--url, --parked)
  Optional fields only get 2 and 3 (and none of it when ANSWER_OPTIONAL_FIELDS is off): never asked, never drafted.
"""

import re
from pathlib import Path

from applying.answers import about_job
from applying.answers.ask_you import ask_user, wait_for_answer
from applying.answers.draft import draft_answer
from applying.answers.education import date_answer, degree_answer, major_answer, unclear_date
from applying.answers.learned import load_learned, remember
from applying.answers.matching import CHOICE_KINDS, fit, label_key, pick_decline, question_key
from applying.answers.place import choose_place
from applying.answers.school import choose_school
from applying.answers.ssn import as_asked
from applying.answers.work_history import work_answer
from applying.park_reasons import Blocked, UNKNOWN_QUESTION
from applying.run.notify import ping
from config.answers import ANSWER_RULES, NEVER_ANSWER
from config.apply_settings import ANSWER_OPTIONAL_FIELDS, ASK_ABOUT_UNKNOWN, DRAFT_FREE_TEXT, LEARNED_ANSWERS_FILE
from runtime.run_mode import approving, full_auto, parking_enabled
from scoring.resume_loader import resume_values
from views import ui


def _saved(answers: dict, key: str) -> str | None:
    """A saved answer. Older ones can have the word "required" at the end of the question, which labels no longer keep."""
    return answers.get(key, answers.get(f"{key} required"))


class Answerer:
    """Answers form questions for one job. `ask` is input() by default (a stand-in in tests)."""

    def __init__(self, resume: dict, job: dict, ask=ui.ask, learned_file=LEARNED_ANSWERS_FILE,
                 ask_unknown: bool = ASK_ABOUT_UNKNOWN, draft_free_text: bool = DRAFT_FREE_TEXT,
                 drafter=None, answer_optional: bool = ANSWER_OPTIONAL_FIELDS):
        self.resume = resume
        self.job = job
        self.values = resume_values(resume, job.get("search_location"))   # that location's first address
        studied = (resume.get("education") or [{}])[0]
        self.education = studied if isinstance(studied, dict) else {}   # the first one listed
        self.ask = ask
        self.learned_file = Path(learned_file)
        self.ask_unknown = ask_unknown
        self.draft_free_text = draft_free_text
        self.answer_optional = answer_optional
        self.drafter = drafter or (lambda question: draft_answer(question, self.resume, self.job))
        self.learned = load_learned(self.learned_file)
        self.nobody_here = False   # --full-auto: a question got no answer, so the next ones don't wait for one

    def answer(self, field: dict) -> tuple[str | None, str]:
        """(value, source) for one field. value None = left for you; "" = deliberately blank.

        field: {"label", "kind", "options", "required"}   (no "required" key = treated as required)
               "section": "education" for a field in an education block (applying/answers/education.py), "work" for one of a job
               in your work history, with its "part" and "job" (applying/answers/work_history.py); "max": the most characters it takes
               "search" (dropdowns you can type in): search(text) -> the options that brings up
        source: rule | given (by you, for this job) | other (your school isn't listed) | learned | draft | asked | blank | never | skipped | unknown
        Raises Blocked when a required question has no answer and parking is on (applying/park_reasons.py).
        """
        label, kind, options = field["label"], field["kind"], field.get("options") or []
        required = field.get("required", True)
        if re.search(NEVER_ANSWER, label, re.IGNORECASE):
            return None, "never"
        given = _saved(self.job.get("given") or {}, question_key(label, field.get("nth")))   # you answered this one for this job, from Discord
        if given is not None:
            value = fit(as_asked(given, label, field.get("max")), kind, options)
            if value is not None:
                return value, "given"
        work = field.get("section") == "work"   # a job of your work history: nothing but that job answers it, and nothing is remembered
        if work and (required or self.answer_optional or field["job"]["required"]):
            value = work_answer(self.resume, {**field, "options": options})
            if value == "":
                return "", "blank"
            fitted = fit(value, kind, options) if value else None
            if value and fitted is None and options and field.get("search"):
                fitted = fit(value, kind, field["search"](value) or options)
            if fitted is not None:
                return fitted, "rule"
        if not required and not self.answer_optional:
            return None, "skipped"      # ANSWER_OPTIONAL_FIELDS is off: optional fields stay blank

        date = date_answer(self.education, {**field, "options": options})
        if date:
            return date, "rule"
        unclear = work or unclear_date(label, field.get("section"))   # "End date year" of a job: no rule or saved answer fits

        abroad = about_job.work_abroad(label, self.job)   # the right to work in another country: only you know
        left = work or bool(abroad)   # never drafted
        unclear = unclear or abroad == "job"   # it doesn't say which country, so a saved answer may be about another one
        for pattern, answer in [] if unclear or abroad else ANSWER_RULES:
            if re.search(pattern, label, re.IGNORECASE):
                result = self._from_rule(answer, kind, options, field.get("search"), label, bool(field.get("number")), field)
                if result is not None:
                    return result
                if answer == "@LEFT":   # not clear which job, or one you still have: ask, never reuse or make up a reason
                    unclear = left = True
                elif answer == "@ASK":   # only you know: a saved answer counts, the model never writes one
                    left = True
                break  # the rule matched but its answer isn't one of this question's options

        key = label_key(label)
        if not unclear and unclear_date(label, None):
            key = f"education {key}"   # in an education block: kept apart from the same question about a job
        learned = None if unclear else _saved(self.learned, key)
        if learned is not None:
            value = fit(as_asked(learned, label, field.get("max")), kind, options)
            if value is not None:
                return value, "learned"

        if not required:
            return None, "unknown"      # optional and nothing answers it: left blank, never asked or drafted

        if kind == "textarea" and self.draft_free_text and not left:
            text = self.drafter(label)
            if text:
                return text, "draft"

        if self.ask_unknown:
            if parking_enabled():
                # --full-auto: you may be at the terminal, so wait a while for an answer (not when Discord started this); otherwise park the job
                value = wait_for_answer(self.job, label, kind, options) if full_auto() and not approving() and not self.nobody_here else None
                if value is None:
                    self.nobody_here = True
                    raise Blocked(UNKNOWN_QUESTION, " ".join(label.split())[:120])
            else:
                ping()   # --url / --parked: a question is waiting for you
                value = ask_user(self.ask, label, kind, options)
            if value is not None:
                if not unclear and not field.get("nth"):   # asked more than once on the page: each has its own answer
                    self.learned = remember(self.learned_file, key, value)
                return value, "asked"
        return None, "unknown"

    def _from_rule(self, answer, kind: str, options: list[str], search=None, label: str = "", number: bool = False, field: dict | None = None):
        if answer in ("@SALARY", "@WORKED_HERE", "@ONSITE", "@TRAVEL", "@TRAVEL_PERCENT", "@US_PERSON", "@LEFT"):
            value = (about_job.why_left(label, field or {}, self.resume) if answer == "@LEFT" else about_job.salary_answer(label, self.job, number) if answer == "@SALARY"
                     else about_job.worked_here(label, self.job, self.resume) if answer == "@WORKED_HERE"
                     else about_job.onsite_ok(label, self.job) if answer == "@ONSITE" else about_job.travel_ok(label) if answer == "@TRAVEL"
                     else about_job.travel_percent(options) if answer == "@TRAVEL_PERCENT" else about_job.us_person(self.resume))
            if value and kind in CHOICE_KINDS and not options:   # its choices couldn't be read
                return None
            fitted = fit(value, kind, options) if value else None
            return (fitted, "rule") if fitted else None
        if answer == "@ASK":
            return None
        if answer == "@SCHOOL":
            school = self.values["school"]
            if not school:
                return None
            return choose_school(school, options, search) if kind in CHOICE_KINDS else (school, "rule")
        if answer in ("@DEGREE", "@MAJOR"):
            value = (degree_answer if answer == "@DEGREE" else major_answer)(self.education, kind, options, search)
            return (value, "rule") if value else None
        if answer == "@DECLINE":
            if kind in CHOICE_KINDS:
                choice = pick_decline(options)
                return (choice, "rule") if choice else None
            return "", "blank"
        if answer in ("{city}", "{location}") and kind == "combobox" and search:   # a lookup: take the right town or none
            place = choose_place(self.values["city"], self.values["state"], options, search)
            return (place, "rule") if place else None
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
            fitted = fit(text, kind, options)
            if fitted is None and kind == "combobox" and options and search:   # a list that shows only part of itself until you type
                fitted = fit(text, kind, search(text) or options)
            if fitted is not None:
                return fitted, "rule"
        return None
