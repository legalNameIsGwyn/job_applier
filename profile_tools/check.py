"""python -m tools.profile check NAME: is the profile usable? Nothing is run or changed."""

import json
import re

from config import profile_loader as PL
from console.colors import bad, good, paint, warn
from documents.fallback_summary import fallback_problems
from profile_tools.lookups import effective, GENERIC, resume_path
from profile_tools.terminal import banner

_PROMPT_VALUES = {
    "SCORING_PROMPT": dict(name="x", location="x", skills="x", n_roles=1, experience_lines="x", job_title="x",
                           company="x", job_location="x", description="x", field="x", level="x", focus="x",
                           score_note=""),
    "TAILOR_PROMPT": dict(resume_facts="x", job_title="x", company="x", description="x", truth_rules="x",
                          years_rule="", keywords="x", max_skills=1, max_projects=1, field="x", level="x"),
    "LETTER_PROMPT": dict(name="x", resume_facts="x", job_title="x", company="x", job_location="x", description="x",
                          truth_rules="x", letter_structure="x", keyword_rule="", years_rule="",
                          authorization_rule="", style_rules="x"),
    "LETTER_KEYWORD_RULE": dict(keywords="x"),
    "LETTER_YEARS_RULE": dict(asked=1, have="1"),
    "LETTER_AUTHORIZATION_RULE": dict(work_authorization="x", availability_clause=""),
    "LETTER_AVAILABILITY_CLAUSE": dict(availability="x"),
    "SUMMARY_YEARS_RULE": {},
    "SUMMARY_SKILLS_SENTENCE": dict(skills="x"),
}


def run_checks(name: str) -> list[tuple[str, str, str]]:
    """[(ok | warn | fail, what was checked, detail)]"""
    out = []
    add = lambda level, what, detail="": out.append((level, what, detail))
    try:
        res = PL.resolve(name)
    except PL.ProfileError as e:
        return [("fail", "profile.py", str(e))]
    add("ok", "profile.py loads", "extends " + " -> ".join(res.chain[1:]) if len(res.chain) > 1 else "")

    found = PL.problems(res)
    for p in found:
        add("fail", "setting names", p)
    if not found:
        add("ok", "every setting name is real and changeable")
    if not res.overrides:
        add("warn", "overrides", "the profile changes nothing, so it searches and scores exactly like the defaults")

    # resume
    path = resume_path(name, res)
    if not path.is_file():
        add("fail", "resume", f"{path} doesn't exist (copy profiles\\{GENERIC}\\resume.json there and fill it in)")
    else:
        try:
            data = PL.read_resume(path)
            if not str(data.get("name", "")).strip():
                add("fail", "resume", "resume.json has no \"name\"")
            elif data.get("name") == "Your Name" or "TEMPLATE" in str(data.get("_readme", "")):
                add("warn", "resume", "still the template: replace every value with your real details")
            else:
                add("ok", "resume.json is valid", f"{len(data.get('skills', []))} skills, "
                                                  f"{len(data.get('experience', []))} role(s), {len(data.get('projects', []))} project(s)")
            if data.get("name") and not data.get("skills"):
                add("warn", "resume", "no skills listed, so the keyword score will be 0 for every job")

            found = fallback_problems(data)
            for p in found:
                add("warn", "summary_fallbacks", p)
            if data.get("summary_fallbacks") and not found:
                add("ok", "summary fallbacks", ", ".join(e["name"] for e in data["summary_fallbacks"]))

            licenses = data.get("licenses")

            if licenses is None:
                add("warn", "licenses", "resume.json has no \"licenses\" list (for example a driver's license), so jobs that "
                                        "require one are flagged as missing. Use [] if you hold none")
                
            elif not isinstance(licenses, list) or not all(
                    (str(x.get("name", "")).strip() if isinstance(x, dict) else str(x).strip()) for x in licenses):
                add("warn", "licenses", "\"licenses\" must be a list and every license needs a \"name\"")
            parent = json.loads(path.read_text(encoding="utf-8")).get("extends")
            if parent:
                add("ok", "resume.json extends", f"{parent}: sections not listed come from profiles\\{parent}\\resume.json")
        except PL.ProfileError as e:
            add("fail", "resume", str(e))

    # search
    terms = effective(res, "SEARCH_TERMS")
    if not isinstance(terms, list) or not terms or not all(isinstance(t, str) and t.strip() for t in terms):
        add("fail", "SEARCH_TERMS", "must be a non-empty list of strings")
    else:
        add("ok", "search terms", f"{len(terms)} term(s)")

    # locations: every place searched should have an address to apply with
    places = effective(res, "LOCATIONS") or [effective(res, "LOCATION")]
    if not isinstance(places, list) or not all(isinstance(p, str) and p.strip() for p in places):
        add("fail", "LOCATIONS", "must be a list of places like [\"Norfolk, VA\", \"Lomita, CA\"]")
    else:
        from scraping.locations import same_place
        try:
            contact = PL.read_resume(path).get("contact") or {} if path.is_file() else {}
        except PL.ProfileError:
            contact = {}
        listed = contact.get("addresses") or {}
        listed = {k: v for k, v in listed.items() if not k.startswith("_")} if isinstance(listed, dict) else listed
        if not isinstance(listed, dict) or not all(isinstance(v, (list, dict)) for v in listed.values()):
            add("fail", "contact.addresses", 'must look like {"Lomita, CA": [{"address": "...", "zip": "..."}]}')
            listed = {}
        missing = [p for p in places if not same_place(p, contact.get("location"))
                   and not any(same_place(p, k) and v for k, v in listed.items())]
        unused = [k for k in listed if not any(same_place(k, p) for p in places)]
        add("warn" if missing else "ok", "locations", f"{len(places)} place(s): " + ", ".join(places)
            + (f". No address listed for {', '.join(missing)}: jobs there are applied to with the "
               f"{contact.get('location') or 'contact'} address" if missing else ""))
        if unused:
            add("warn", "contact.addresses", f"lists {', '.join(unused)}, which this profile doesn't search")

    # numbers
    def number(key, low, high, integer=False):
        value = effective(res, key)
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high \
            and (not integer or float(value).is_integer())
        add("ok" if ok else "fail", key, f"{value}" if ok else f"{value!r} should be a number from {low} to {high}")
    number("MIN_SCORE", 0, 10)
    number("MAX_MIN_YEARS", 0, 30, integer=True)
    number("DEFAULT_MODEL_WEIGHT", 0, 1)
    if effective(res, "MIN_RATINGS") and effective(res, "FULL_TRUST_RATINGS") and \
            effective(res, "MIN_RATINGS") > effective(res, "FULL_TRUST_RATINGS"):
        add("fail", "ratings", "MIN_RATINGS is larger than FULL_TRUST_RATINGS")

    # prompts
    for key, values in _PROMPT_VALUES.items():
        if key not in res.overrides:
            continue
        try:
            res.overrides[key].format(**values)
            add("ok", key, "fills in with every placeholder")
        except (KeyError, IndexError, ValueError, AttributeError) as e:
            add("fail", key, f"can't be filled in ({e!r}). Allowed: " + ", ".join("{" + k + "}" for k in values)
                + ". Write a literal brace as {{ or }}.")

    # patterns
    def regexes(key, patterns):
        bad_ones = []
        for p in patterns:
            try:
                re.compile(p)
            except re.error as e:
                bad_ones.append(f"{p!r}: {e}")
        add("fail" if bad_ones else "ok", key, "; ".join(bad_ones) if bad_ones else f"{len(patterns)} pattern(s) compile")
    try:
        if "BLOCKED_TITLE_WORDS" in res.overrides:
            regexes("BLOCKED_TITLE_WORDS", list(res.overrides["BLOCKED_TITLE_WORDS"]))
        if "LEVEL_SUFFIX_PATTERN" in res.overrides:
            regexes("LEVEL_SUFFIX_PATTERN", [res.overrides["LEVEL_SUFFIX_PATTERN"]])
        if "BLOCKER_PATTERNS" in res.overrides:
            regexes("BLOCKER_PATTERNS", list(res.overrides["BLOCKER_PATTERNS"]))
        if "NOTE_PATTERNS" in res.overrides:
            regexes("NOTE_PATTERNS", [p for _, p in res.overrides["NOTE_PATTERNS"]])
        if "SLOP_PATTERNS" in res.overrides:
            regexes("SLOP_PATTERNS", list(res.overrides["SLOP_PATTERNS"].values()))
        if "ANSWER_RULES" in res.overrides:
            regexes("ANSWER_RULES", [rule[0] for rule in res.overrides["ANSWER_RULES"]])
    except (TypeError, ValueError, IndexError) as e:
        add("fail", "patterns", f"a pattern list has the wrong shape ({e})")

    for key in ("BLOCKED_COMPANIES", "COMMON_TERMS", "CASE_SENSITIVE_TERMS"):
        if key in res.overrides and not (isinstance(res.overrides[key], list) and all(isinstance(v, str) for v in res.overrides[key])):
            add("fail", key, "must be a list of strings")
    if "SKILL_ALIASES" in res.overrides:
        aliases = res.overrides["SKILL_ALIASES"]
        if not (isinstance(aliases, dict) and all(isinstance(v, list) for v in aliases.values())):
            add("fail", "SKILL_ALIASES", "must look like {\"Skill\": [\"other wording\", ...]}")

    # same field name used for documents by another profile?
    folder = PL.profile_dir(name) / "applications"
    add("ok" if folder.is_dir() else "warn", "applications folder",
        "exists" if folder.is_dir() else "will be created the first time documents are made")
    return out


def cmd_check(name: str) -> None:
    banner(f"Checking profile: {name}")
    results = run_checks(name)
    for level, what, detail in results:
        mark = {"ok": good, "warn": warn, "fail": bad}[level]
        print("  " + mark(paint(what, "white", True) + (paint("  " + detail, "gray") if level == "ok" else "  " + detail)))
    fails = sum(r[0] == "fail" for r in results)
    warns = sum(r[0] == "warn" for r in results)
    print()
    if fails:
        tint = {"ok": "cyan", "warn": "yellow", "fail": "red"}[level]
        print("  " + mark(paint(what, "white", True) + (paint("  " + detail, tint, True) if detail else "")))
    print(good(f"Ready to use: python find.py --profile {name}" + (f"   ({warns} warning(s) above)" if warns else "")))
