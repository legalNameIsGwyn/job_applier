"""Rules for skipping jobs. Edit the lists and numbers; no code changes needed.

Patterns are regular expressions (case-insensitive) in raw strings, so write a
backslash once, e.g. r"\bsenior\b".

This file has two parts: EVERYDAY SETTINGS first (the ones you will actually change), then ADVANCED (usually left alone).

WHERE EACH RULE IS USED (a job meets them in this order)
  1. Before the description is fetched:  BLOCKED_TITLE_WORDS, LEVEL_SUFFIX_PATTERN, BLOCKED_COMPANIES   (filtering/title_company.py)
  2. After the description is fetched:   MAX_MIN_YEARS                                                  (filtering/title_company.py)
  3. While scoring (the score becomes 0): BLOCKER_PATTERNS, unless NO_BLOCKER_PATTERN matches            (scoring/model_score.py)
  4. In the detailed check:              HARD_REQ_KINDS, HARD_REQ_CAP, DROP_ON_MISSING_KINDS            (scoring/compat_math.py; set in config/settings.py)

WHICH VALUE WINS: a profile's profile.py beats this file. A list set there REPLACES the whole list here, so a profile
that sets BLOCKED_TITLE_WORDS = ["lead"] no longer blocks "senior" unless it lists it too.
"""

# ==================================================================================================
# EVERYDAY SETTINGS: the ones you will actually change. Everything under ADVANCED can usually be left alone.
# ==================================================================================================

# ---- titles to skip (checked before the description is fetched)
# Titles to skip: seniority words and any kind of job you don't want (call center, telemarketing...).
# Regular expressions, case-insensitive, matched as whole words, so a plural needs its own ending (r"telemarketers?").
BLOCKED_TITLE_WORDS = [
    "senior", r"sr\.?", r"team lead", r"tech(nical)? lead", r"(lead|staff) (software )?(engineer|developer)",
    "principal", "manager", "director", "head of", "architect", "vp", "vice president", "chief", "distinguished", "agent", "special",
    r"call cent(er|re)", r"telemarket\w*", "janitor", "warehouse", "waiter", "crew"
]

# ---- companies to skip
# Staffing agencies to skip (matched as whole words inside the company name). Empty the list to disable.
BLOCKED_COMPANIES = [
    "robert half", "randstad", "teksystems", "kforce", "insight global", "jobot", "apex systems",
    "cybercoders", "aerotek", "adecco", "manpower", "kelly services", "hays", "collabera",
    "experis", "staffmark", "judge group", "yoh",
]

# ---- experience (checked after the description)
# Reject only when EVERY experience requirement in the posting asks for more than this
# many years (you have roughly 1.5). "1-3 years" passes; "3+ years" does not.
MAX_MIN_YEARS = 2

# ==================================================================================================
# ADVANCED: usually left alone
# ==================================================================================================

# ---- level suffixes in titles
# "Software Engineer III", "Developer 4", ... (I, II, 1 and 2 are allowed)
LEVEL_SUFFIX_PATTERN = r"\b(?:engineer|developer|analyst|programmer|tester|administrator)\s*(?:iii|iv|v|3|4|5)\b"

# ---- your years of experience
# Your years of work experience, used to flag "asks 3+ years, you have about 1.4".
# None = work it out from the dates in data/resume.json (overlapping roles count once;
# internships, projects and school are not counted). Or set a number, e.g. 1.5.
MY_YEARS_EXPERIENCE = None

# ---- clearance and citizenship
# Postings matching any of these need a clearance or US citizenship.
# A pattern with "citizen" in it is a citizenship rule; the rest are clearance rules.
BLOCKER_PATTERNS = [
    # ---- clearance
    r"security clearance",
    r"\bts\s*/\s*sci\b",
    r"top[- ]secret",
    r"\b(secret|ts)([- ]level)? (security )?clearance",
    r"\bsecret (or|and) (higher|above)",
    r"\binterim secret",
    r"active (dod )?clearance",
    r"clearance (is )?required",
    r"clearance( level)?\s*[:\-]\s*(secret|top secret|ts|confidential|public trust)",
    r"clearance[- ]eligible",
    r"clearance eligibility",
    r"(hold|possess|maintain|obtain)( and maintain)? (an?|the) (active |current |valid )?(dod )?clearance",
    r"(hold|obtain|eligible for|able to obtain) (an?|the) public trust",
    r"public trust (position|clearance|determination|investigation)",
    r"access to classified (information|material|materials|systems|networks)",
    r"polygraph",
    # ---- citizenship
    r"(u\.?s\.?|united states) citizen(ship)?\s+(is\s+)?(required|only)",
    r"must be (a )?(u\.?s\.?|united states) citizen",
    r"\bcitizen of the (u\.?s\.?|united states)",
    r"requires? (u\.?s\.?|united states) citizenship",
    r"citizenship (is )?required",
    r"u\.?s\.? citizens? only",
    r"(?<!\bno )(?<!\bnot )\b(active|current|valid)\s+(dod\s+)?(secret|top secret|ts/sci|ts)\b",  
]

# ...unless the posting says one of these (e.g. "no clearance required").
NO_BLOCKER_PATTERN = (
    r"no (security )?clearance"
    r"|clearance (is )?not required"
    r"|not require (a )?(security )?clearance"
    r"|without (a )?clearance"
)


# Skip a job when the highest pay it states is below SALARY_IF_NOT_POSTED (your profile.py; compared per year, an hour x 2080).
# A job that states no pay, or only "from $17", is kept. False = never skip for pay.
SKIP_LOW_PAY = True

from config.profile_loader import apply_overrides  # noqa: E402
apply_overrides(globals())