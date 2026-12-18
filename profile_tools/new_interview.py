"""python -m tools.profile new NAME: the questions, the review, and writing the profile."""

import json
import re
import shutil
from pathlib import Path

import config.settings as S
from config import profile_loader as PL
from console.colors import good, paint
from console.prompts import ask_text, confirm_with_default, pick_number
from profile_tools.lookups import default_value, effective, GENERIC, resume_path
from profile_tools.render_profile import render_profile
from profile_tools.self_id import ask_self_identification, SELF_ID_FIELDS, write_self_identification
from profile_tools.terminal import as_list, banner, fail, note, step
from settings_tools import wizard


def cmd_new(name: str) -> None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name):
        fail("Profile names use lowercase letters, digits, - and _, and can't start with _ (that's for templates).")
    folder = PL.profile_dir(name)
    if PL.profile_file(name).exists():
        fail(f"Profile '{name}' already exists ({PL.profile_file(name)}). Edit that file, or pick another name.")
    existing = PL.list_profiles()
    keep_resume = (folder / "resume.json").is_file()
    total = 11

    banner(f"New profile: {name}", "a few questions, then it writes profiles\\" + name + "\\")
    note("Press Ctrl-C at any point to cancel; nothing is written until the end.")

    # 1 ---------------------------------------------------------------------------------------
    step(1, total, "Where should it start from?")
    options = [("Fresh", "the shared defaults and a blank resume template")]
    if existing:
        options += [("Copy an existing profile", "its settings and resume become yours to change"),
                    ("Extend an existing profile", "only the differences are stored; the rest follows the parent")]
    mode = ["fresh", "copy", "extend"][pick_number("Choose", options) - 1]
    source = source_res = None
    if mode != "fresh":
        print()
        source = existing[pick_number("Which one?", [(p, "") for p in existing]) - 1]
        try:
            source_res = PL.resolve(source)
        except PL.ProfileError as e:
            fail(str(e))
    base_res = source_res if mode == "extend" else None   # what "unchanged" means for each setting

    # 2 ---------------------------------------------------------------------------------------
    step(2, total, "What kind of jobs is this profile for?")
    note('A few words, like "IT support", "accounting" or "cloud engineering". It fills in the shared prompts.')
    field = re.sub(r'[\\"{}]', "", ask_text("Field", required=True)).strip()

    # 3 ---------------------------------------------------------------------------------------
    step(3, total, "What level?")
    level = ["entry-level", "mid-level"][pick_number("Level", [("Entry-level", "junior, associate, first jobs"),
                                                         ("Mid-level", "a few years of experience expected")]) - 1]
    # a source profile with its own full prompts would hide the field; offer to switch to the shared ones
    custom = [k for k in ("SCORING_PROMPT", "TAILOR_PROMPT") if source_res is not None and k in source_res.overrides]
    use_shared = True
    if custom:
        print()
        use_shared = confirm_with_default(f"{source} has its own prompts. Use the shared prompts for {field} instead?")

    # 4 ---------------------------------------------------------------------------------------
    step(4, total, "What should it search for?")
    if source_res is not None:
        note(f"{source} searches for: " + ", ".join(effective(source_res, "SEARCH_TERMS") or []))
    note("Job titles, separated by commas. Each one is searched on every site.")
    terms = as_list(ask_text("Search terms", required=True))

    # 5 ---------------------------------------------------------------------------------------
    step(5, total, "Where?")
    location = ask_text("Location", effective(base_res or source_res, "LOCATION"))

    # 6 ---------------------------------------------------------------------------------------
    step(6, total, "How many years of experience is too many?")
    note("Postings asking for more than this are skipped without costing any model time.")
    years_default = effective(source_res, "MAX_MIN_YEARS") if source_res else (2 if level == "entry-level" else 6)
    years = int(ask_text("Years", years_default,
                    validate=lambda r: None if r.isdigit() and int(r) <= 30 else "Enter a whole number from 0 to 30."))

    # 7 ---------------------------------------------------------------------------------------
    step(7, total, "What score is good enough?")
    note("One cutoff for everything: documents are made, jobs are listed and applications are offered at this score or above.")

    def check_score(raw):
        try:
            return None if 0 <= float(raw) <= 10 else "Enter a number from 0 to 10."
        except ValueError:
            return "Enter a number from 0 to 10."
    min_score = float(ask_text("Minimum score (0-10)", effective(source_res, "MIN_SCORE") or S.MIN_SCORE, validate=check_score))

    # 8 ---------------------------------------------------------------------------------------
    step(8, total, "How much should keyword matching count?")
    note("The keyword score is how many of your resume's skills the posting mentions. It helps most when your")
    note("resume uses the same words as the postings. Percent of the final score (the rest comes from the model).")
    weight_default = round((1 - float(effective(source_res, "DEFAULT_MODEL_WEIGHT") or S.DEFAULT_MODEL_WEIGHT)) * 100)
    keyword_pct = int(ask_text("Keyword weight %", weight_default,
                          validate=lambda r: None if r.isdigit() and int(r) <= 100 else "Enter a whole number from 0 to 100."))

    # 9 ---------------------------------------------------------------------------------------
    step(9, total, "Words postings in this field often ask for (optional)")
    note('For example "Active Directory, ServiceNow, VPN". They feed the keyword score and the "gaps" list.')
    note("Press Enter to keep the current list.")
    common = as_list(ask_text("Common terms"))

    # 10 --------------------------------------------------------------------------------------
    step(10, total, "Resume")
    resume_from = None
    if keep_resume:
        print(good(f"Found a resume.json already in profiles\\{name}\\ and I'll keep it."))
    else:
        options = [("Copy the generic template", "then fill it in with your real details")]
        if source:
            options.append((f"Copy {source}'s resume", "then adjust it for this field"))
        options += [("Copy a resume.json from a path", ""), ("Skip for now", "commands stop until a resume is added")]
        pick = pick_number("Choose", options, default=2 if source else 1)
        labels = [o[0] for o in options]
        picked = labels[pick - 1]
        if picked.startswith("Copy the generic"):
            resume_from = PL.profile_dir(GENERIC) / "resume.json"
        elif picked.startswith("Copy ") and source and picked == f"Copy {source}'s resume":
            resume_from = resume_path(source, source_res)
        elif picked.startswith("Copy a resume"):
            def check_path(raw):
                p = Path(raw.strip('"'))
                if not p.is_file():
                    return "No file there."
                try:
                    json.loads(p.read_text(encoding="utf-8"))
                except ValueError:
                    return "That file isn't valid JSON."
            resume_from = Path(ask_text("Path to resume.json", required=True, validate=check_path).strip('"'))
        if resume_from is not None and not resume_from.is_file():
            fail(f"Can't find {resume_from} to copy.")

    # 11 --------------------------------------------------------------------------------------
    self_id: dict = {}
    if resume_from is not None and resume_from.parent.name == GENERIC:
        step(11, total, "Form self-identification answers (optional, private)")
        note("Used only to answer voluntary questions on application forms (gender, race, veteran, disability...).")
        note("They are never put in a resume or cover letter. Press Enter to skip any field; a skipped field")
        note("makes the form's 'decline to answer' option get picked. You can edit them later in resume.json.")
        if confirm_with_default("Fill them in now?", default=False):
            self_id = ask_self_identification()
    else:
        step(11, total, "Form self-identification answers")
        note("Skipped: this profile keeps an existing resume. Edit \"self_identification\" in its resume.json to set them.")

    # what to write: only differences from the base -------------------------------------------
    values: dict = {}
    if mode == "copy":
        values.update({k: v for k, v in source_res.overrides.items() if k not in ("RESUME_FILE", "APPLICATIONS_DIR")})

    def put(key, value, force=False):
        base = effective(base_res, key) if base_res else default_value(key)
        if force or value != base:
            values[key] = value
        else:
            values.pop(key, None)

    put("SEARCH_TERMS", terms, force=True)
    put("LOCATION", location)
    put("MAX_MIN_YEARS", years)
    put("MIN_SCORE", min_score if min_score != int(min_score) else int(min_score))
    put("DEFAULT_MODEL_WEIGHT", round(1 - keyword_pct / 100, 2))
    if common:
        put("COMMON_TERMS", common, force=True)
    put("JOB_FIELD", field, force=True)
    put("JOB_LEVEL", level)
    if use_shared:
        for key in custom:
            if mode == "copy":
                values.pop(key, None)
            else:  # extend: the parent's prompt would be inherited, so set the shared one back explicitly
                values[key] = default_value(key)

    # review ----------------------------------------------------------------------------------
    print()
    banner("Review", f"profiles\\{name}\\profile.py")
    rows = [("Field", f"{field} ({level})"), ("Starts from", {"fresh": "defaults", "copy": f"a copy of {source}",
                                                           "extend": f"extends {source}"}[mode]),
            ("Search terms", ", ".join(terms)), ("Location", location), ("Max years asked", years),
            ("Minimum score", f"{min_score:g}"), ("Keyword weight", f"{keyword_pct}%"),
            ("Common terms", ", ".join(common) or "(unchanged)"),
            ("Prompts", f"shared, for {field}" if use_shared else f"{source}'s own"),
            ("Resume", "kept" if keep_resume else f"copied from {resume_from}" if resume_from else "NOT SET YET"),
            ("Self-ID answers", f"{len(self_id)} of {len(SELF_ID_FIELDS)} filled in" if self_id else "left empty (decline)")]
    for label, value in rows:
        print(f"  {paint(label.ljust(16), 'cyan')} {value}")
    print()
    if not confirm_with_default("Create this profile?"):
        raise SystemExit("Cancelled. Nothing was written.")

    # write -----------------------------------------------------------------------------------
    (folder / "applications").mkdir(parents=True, exist_ok=True)
    PL.profile_file(name).write_text(
        render_profile(name, f"{field}, {level}", source if mode == "extend" else None, values), encoding="utf-8")
    if resume_from is not None:
        shutil.copyfile(resume_from, folder / "resume.json")
        write_self_identification(folder / "resume.json", self_id)

    print()
    print(good(f"Created profiles\\{name}\\  (profile.py" + (", resume.json" if (folder / "resume.json").is_file() else "")
               + ", applications\\)"))
    print()
    if confirm_with_default("Set up how the program runs for this profile too (pace, submitting, fresh jobs, answer review)?"):
        wizard.run(profile=name)   # asks a few more questions and writes them into this profile
        print()
    print(paint("Next", "white", True))
    if not (folder / "resume.json").is_file():
        print(f"  1. Add profiles\\{name}\\resume.json (copy profiles\\{GENERIC}\\resume.json and fill it in)")
    elif resume_from is not None and resume_from.parent.name == GENERIC:
        print(f"  1. Fill in profiles\\{name}\\resume.json with your real details (it's a template now)")
    else:
        print(f"  1. Adjust profiles\\{name}\\resume.json for {field} if needed")
    print(f"  2. python -m tools.profile check {name}")
    print(f"  3. python find.py --profile {name}")
    print(f"  4. python -m tools.rating --profile {name}      (rate ~10 jobs so the scores can be tuned)")
