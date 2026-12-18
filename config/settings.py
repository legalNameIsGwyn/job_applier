"""General settings. Edit freely; nothing here needs code changes.

The code reads these values when it starts. Your resume is NOT in this folder:
it stays at RESUME_FILE below.

This file has two parts: EVERYDAY SETTINGS first (the ones you will actually change), then ADVANCED (usually left alone).

WHICH VALUE WINS (highest first)
  1. A command-line flag for that run (--min-score, --days, --top, --profile ...).
  2. The active profile's profiles/<name>/profile.py. A profile that EXTENDS another beats its parent.
     A list or dict set there REPLACES the whole list in this file; it is not added to it.
  3. An environment variable, where one exists (OLLAMA_MODEL, JOBS_DB). A profile's OLLAMA_MODEL still beats it.
  4. The value in this file.
Machine-wide settings (files, database, browser, timeouts...) can't be changed by a profile: see LOCKED in
config/profile_loader.py. What a profile changes, and where each value comes from:  python -m tools.profile show NAME
"""

import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent  # the folder that contains find.py

DEFAULT_PROFILE = "software"   # the profile used when you don't pass --profile
ACTIVE_PROFILE = DEFAULT_PROFILE

# ==================================================================================================
# EVERYDAY SETTINGS: the ones you will actually change. Everything under ADVANCED can usually be left alone.
# ==================================================================================================

# ---- what to search
SITES = ["linkedin", "indeed"]   # add "freehire" to search freehire.me too (FREEHIRE_FILTERS below)
SEARCH_TERMS = [
    "junior software engineer",
    "software developer",
    "python developer",
    "associate software engineer",
]
LOCATION = "Norfolk, VA"
LOCATIONS = []              # several places to search, e.g. ["Norfolk, VA", "Lomita, CA"]; empty = just LOCATION.
                            # A job is applied to with the first address listed for the place that found it
                            # (contact.addresses in resume.json).
JOB_FIELD = "software"      # the kind of job, as it reads in a sentence ("jr software engineer"); fills {field} in the prompts
JOB_LEVEL = "entry-level"   # "entry-level" or "mid-level"; fills {level} in the prompts
RESULTS_WANTED = 5          # per site, per search term
HOURS_OLD = 24              # only jobs posted in the last N hours
MAX_APPLICANTS = None       # LinkedIn only: skip jobs with more applicants than this (None = don't filter)

# ---- how good a match to keep, and how old is too old
MIN_SCORE = 5               # the lowest score (0-10) worth documents or an application
STALE_AFTER_DAYS = 7        # a job scored longer ago than this is stale: it gets no new documents and is not applied to (--days changes it for one run)

# ---- the local model
# The OLLAMA_MODEL environment variable, if set, overrides the name below:
#   PowerShell:  $env:OLLAMA_MODEL = "qwen3.5:4b"
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")

# ---- documents
MAKE_DOCS = True            # create a resume + cover letter automatically after scoring

# ==================================================================================================
# ADVANCED: usually left alone
# ==================================================================================================


# A CSV of jobs to click through and apply to by hand, next to each profile's applications folder.
CSV_LOG = True
CSV_FORMAT = "xlsx"   # the applications list's file type: "xlsx" or "csv"

# ------------------------------------------------------------ status sync (sheet <-> database)
# The words the sheet's status column may hold (this is also its dropdown). Anything else becomes "other"
# and the text you typed moves to the notes column.
STATUS_WORDS = ["applied", "screening", "interview", "offer", "rejected", "ghosted", "withdrawn",
                "skipped", "closed", "parked", "held", "submitting", "submitted-unverified", "other"]
STATUS_SYNONYMS = {"auto-applied": "applied"}   # other wording -> the word it means
STATUS_SYNC_AUTO = True                         # sync during find.py and apply.py (python -m tools.sheet_sync always works)

# --------------------------------------------------------------------- files and folders
RESUME_FILE = PROJECT_DIR / "data" / "resume.json"                 # your resume data (stays outside config/)
DB_PATH = os.environ.get("JOBS_DB") or str(PROJECT_DIR / "data" / "jobs_db.sqlite")             # the jobs database
CALIBRATION_FILE = PROJECT_DIR / "data" / "calibration.json"       # score tuning learned from your ratings
APPLICATIONS_DIR = PROJECT_DIR / "data" /"applications"           # generated resumes and cover letters

# -------------------------------------------------------------- scraping: LinkedIn
LINKEDIN_RESULTS_WANTED = 5   # LinkedIn blocks big pulls
LINKEDIN_JOBSPY_FETCH_DESCRIPTIONS = False  # False = JobSpy won't open every job page
# find.py's slower fetcher fills descriptions in instead

# LinkedIn applicant-count filter (MAX_APPLICANTS is under EVERYDAY SETTINGS above)
KEEP_UNKNOWN_APPLICANTS = True   # keep jobs whose page shows no usable count


# ----------------------------------------------------------------------------- local model (more)
REQUEST_TIMEOUT_SECONDS = 180      # a stuck model call is abandoned after this long
SCORING_TEMPERATURE = 0            # 0 = most repeatable scoring
WRITING_TEMPERATURE = 0.3          # a little variety for summaries and cover letters
DESCRIPTION_CHARS_SCORING = 2000   # how much of a posting the model reads when scoring
DESCRIPTION_CHARS_WRITING = 3000   # ...and when tailoring the resume / writing the letter
MAX_CONSECUTIVE_FAILURES = 3       # stop after this many model failures in a row

# ------------------------------------------------------------------------------- scraping
AVAILABLE_SITES = ["linkedin", "indeed", "freehire"]  # sites the scraper knows how to handle

# freehire (freehire.me): a free job aggregator with a public API (no key, no account; personal use).
# LOCATION is sent as a city ("Norfolk, VA" -> cities=Norfolk; "Remote" -> work_mode=remote).
# Extra filters go here, named as in https://freehire.me/docs/api. Naming any of cities, metros, countries,
# regions or work_mode replaces the LOCATION filter. A list value means "any of these".
#   e.g. {"countries": "us", "work_mode": ["remote", "hybrid"], "seniority": ["junior", "middle"]}
FREEHIRE_FILTERS = {}
COUNTRY_INDEED = "USA"
DELAY_BETWEEN_SEARCH_TERMS = 5.0          # seconds
DESCRIPTION_FETCH_DELAY = (1.5, 3.5)      # random pause (min, max seconds) between LinkedIn pages
DESCRIPTION_FETCH_TIMEOUT = 20            # seconds per LinkedIn page
DESCRIPTION_FETCH_ATTEMPTS = 3            # tries per job before it is left for the next run (a 429 or a page with no text counts as a try)

# How hard to check that postings are still open: "off" | "basic" | "thorough". What each one means: config/presets.py.
# The five settings below are None = follow CHECK_IF_OPEN. Write True or False to decide just that one.
CHECK_IF_OPEN = "basic"
CHECK_AVAILABILITY = None                 # drop postings that are already closed (LinkedIn is read from the page the description fetch downloads anyway: no extra request)
CHECK_AVAILABILITY_OTHER_SITES = None    # also ask Indeed and other sites whether a posting is open: one extra request per job, and many sites just answer "unknown"

AVAILABILITY_ASK = None                   # after the summary, ask you about saved jobs the sites would not answer for (only when you are at the keyboard)
AVAILABILITY_RECHECK = None               # find.py also re-checks saved jobs that have documents and marks the closed ones (one request each)
INDEED_BROWSER_CHECK = None               # check Indeed postings in a real browser for Indeed's own "This job has expired" banner (plain requests are refused, so Indeed jobs otherwise end up in "check yourself")
INDEED_STALE_DAYS = 14                    # ...but only jobs added at least this many days ago AND not checked within this many days (0 = every Indeed job, every time)
AVAILABILITY_RECHECK_DAYS = 1             # skip a job checked within this many days (0 = check every job every run; python -m tools.recheck_jobs --availability ignores this)

RATE_LIMIT_BACKOFF_SECONDS = 30           # first wait after a 429; doubles/triples on repeats
RATE_LIMIT_STOP_AFTER_JOBS = None         # stop fetching for the whole run after this many jobs in a row end on a 429 (None = never; each job just gives up on its own)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

# ------------------------------------------------------------------------ stopping a run
# Ctrl-C while the descriptions are downloading stops the download.
STOP_FETCH_THEN_SCORE = True   # True = score the descriptions already downloaded; False = go straight to the summary

# ----------------------------------------------------------------------------- documents
MAX_DOCS_PER_RUN = None     # most NEW jobs to make documents for per run
MAX_PROJECTS = 3          # projects shown on the resume (fewer if the resume would run past one page)
MIN_PROJECTS = 2          # projects kept even when the resume runs long
MAX_BULLETS = 3           # bullets shown per job and per project
TAILOR_MAX_SKILLS = 12    # only read by older TAILOR_PROMPTs that still ask for {max_skills}
FONT = "Calibri"
COVER_LETTER_GREETING = "Good day,"
COVER_LETTER_SIGN_OFF = "Sincerely,"
REVIEW_BRIDGES = False   # scheduled or piped runs never ask.

# ------------------------------------------------------------------------------ file names
# Names are built from your resume.json and the job. ".docx" is added for you.
# Available placeholders (letters, digits, "-", "_" and "." only; anything else becomes "_"):
#   {name}     your full name from resume.json, e.g. Jane_Doe
#   {first}    first word of your name         {last}   last word of your name
#   {company}  the job's company               {title}  the job title
#   {hash}     6 characters unique to the posting URL   {date}  today, YYYY-MM-DD
# The folder name must stay unique per job (keep {hash}); it is how finished jobs are recognized.
RESUME_FILENAME = "{name}_Resume"
COVER_LETTER_FILENAME = "{name}_Cover_Letter"
APPLICATION_FOLDER = "{company}_{title}_{hash}"
NOTES_FILENAME = "notes.txt"    # the review notes saved in each application folder

# ------------------------------------------------------------------- scores and rating
DEFAULT_MODEL_WEIGHT = 0.7      # before you rate any jobs: 70% model score, 30% keyword score
MIN_RATINGS = 50               # fewest hand ratings needed to tune the scores
FULL_TRUST_RATINGS = 100        # below this many ratings the fit is pulled toward the defaults (fully trusted at this many)
RATING_BATCH_SIZE = 20          # jobs shown per `python rating.py`
RATING_DESC_CHARS = 2000         # how much of each description is shown while rating
RATING_DESCRIPTION = "summary"  # "summary", "excerpt" (first RATING_DESC_CHARS characters) or "full"
RATING_SUMMARY_BULLETS = 3      # bullets per section
RATING_SHOW_MODEL_NOTES = True  # show the model's matched skills and gaps
FIT_ON_ALL_RATINGS = True       # True = every rating you've ever made counts; False = latest batch only
CALIBRATION_HISTORY_LIMIT = 50  # past calibrations kept in calibration.json
SHOW_DEFAULT_COUNT = 10         # rows printed by `python show_jobs.py`

SUMMARY_AFTER_RUN = True      # print the summary at the end of find.py
SUMMARY_DAYS = 1              # how far back "new" reaches
SUMMARY_TOP = 5              # best matches listed
SUMMARY_DIR = PROJECT_DIR / "data" / "reports"   # optional: where --html reports are saved

# ------------------------------------------------------------------- rating

RATING_CARD_WIDTH = None       # None = fit the terminal; or a number like 90
RATING_CARD_MAX_WIDTH = 100    # cap used when RATING_CARD_WIDTH is None

COMPAT_DETAIL = True      # the extra model call for jobs at or above MIN_SCORE
HARD_REQ_CAP = 60         # detailed % is capped here when a hard requirement is missing
HARD_REQ_KINDS = ("clearance", "work_authorization")   # a missing required item of these caps the detailed %; licenses and certifications are only flagged
DROP_ON_MISSING_KINDS = ("clearance",)   # a required item of these kinds you lack DROPS the job after the detailed check. Add "work_authorization" to drop those too; licenses and certifications are only flagged

MAX_BRIDGE_LINES = 5      # bridge lines proposed per job

# Tailoring mode: "auto", "standard", "bridge" or "boilerplate".
# auto picks one per job from its compatibility percentage.
TAILOR_MODE = "auto"
TAILOR_AUTO_BRIDGE_BELOW = 60       # compatibility under this uses bridge
TAILOR_AUTO_BOILERPLATE_BELOW = 30  # compatibility under this uses boilerplate

# (The terminal's colors and clickable links are in config/theme.py.)

# ------------------------------------------------------------------------------ run log
LOG_ENABLED = True                         # write every action to a log file (one file per day)
LOG_DIR = PROJECT_DIR / "data" / "logs"    # e.g. data/logs/2026-11-30.log
LOG_KEEP_DAYS = 30                         # older log files are deleted when a run starts

from config.profile_loader import apply_overrides  # noqa: E402
apply_overrides(globals())

from config.presets import finish  # noqa: E402
finish(globals())