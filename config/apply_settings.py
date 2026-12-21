"""Settings for apply.py (the form filler). Edit freely.

apply.py opens each application in a browser window and fills in everything it can. A normal run then
STOPS: you read the form, fix anything wrong, and send it yourself. It clicks Submit only when you ask it to:
  apply.py --url <job link> --submit    asks "Submit this application?" for that one job
  apply.py --full-auto                  with SUBMIT_MODE = "safe-sites" or "all-sites" (see the submit policy section below)

This file has two parts: EVERYDAY SETTINGS first (the ones you will actually change), then ADVANCED (usually left alone).

WHICH VALUE WINS (highest first)
  1. A command-line flag for that run (--top, --days, --min-score, --profile ...).
  2. The active profile's profiles/<name>/profile.py (a child profile beats its parent). A list or dict set
     there REPLACES the one in this file; it is not added to it.
  3. The value in this file.
Machine-wide settings (browser, paths, the LinkedIn daily limits, PARK_BLOCKED...) can't be changed by a profile: see LOCKED
in config/profile_loader.py. What a profile changes, and where each value comes from:  python -m tools.profile show NAME
"""

from config.settings import PROJECT_DIR

# ==================================================================================================
# EVERYDAY SETTINGS: the ones you will actually change. Everything under ADVANCED can usually be left alone.
# ==================================================================================================

# ---- how many
APPLY_MAX_PER_RUN = 10      # most jobs to open per run
DAILY_APPLY_CAP = None              # most jobs filled or applied to per day for this profile (None = no cap)

# ---- which sites to fill
# True = fill applications on that site. Greenhouse, Lever, Ashby, Workday and "generic" have fillers.
# "linkedin" (Easy Apply) and "indeed" (Indeed's own forms) have NO filler yet: True or False only changes
# the notice shown for those jobs ("filler isn't built yet" vs "turned off").
ENABLED_SITES = {
    "greenhouse": True,
    "lever": True,
    "ashby": True,
    "workday": True,
    "linkedin": True,    # Easy Apply: no filler yet
    "indeed": False,     # Indeed's own forms: no filler yet    
    "generic": True,     
    # iCIMS, Taleo, SmartRecruiters, Workable, employer career pages...
}

# ---- submitting (see docs/applying.md)
SUBMIT_MODE = "dry-run"   # --full-auto only: "off" = never submit | "dry-run" = fill, then log whether it WOULD be submitted and why not (start here, read a few verdicts) | "safe-sites" = really click Submit on Greenhouse, Lever and Ashby | "all-sites" = also Workday and every other site. A job below the score floor, or on a site that is not allowed, is "held" for you

# ---- speed and safety
PACING = "normal"   # "cautious" | "normal" | "fast": how long it pauses between postings, fields and applications, and how long it waits after a LinkedIn wall. What each one means: config/presets.py
# The next two are machine-wide: a profile can't change them.
LINKEDIN_DAILY_MAX = 35             # most LinkedIn pages opened in your logged-in browser per day, all profiles and runs together (None = no limit)
BROWSER_MINIMIZED = True   # --full-auto only (chromium): the browser window starts minimized; attended runs open it normally

# ==================================================================================================
# ADVANCED: usually left alone
# ==================================================================================================


# ------------------------------------------------------------------- filling forms
AUTO_ADVANCE = True        # click Next/Continue on its own when nothing on the page needs you (every site with a multi-page form)
MAX_FORM_PAGES = 12        # most pages to walk through on one application
WORKDAY_AUTO_ADVANCE = None   # None = follow AUTO_ADVANCE. True or False here decides just for Workday
SIGN_IN_SITES = ["workday"]   # sites that always need you to sign in: their jobs are not opened, you get the link in Discord (applying/sign_in.py). Sites that asked for a sign-in before are added by themselves. [] = only those
WORKDAY_MAX_STEPS = None      # None = follow MAX_FORM_PAGES
GENERIC_AUTO_ADVANCE = None   # the same two, for every other site ("generic")
GENERIC_MAX_STEPS = None
CHECK_STILL_OPEN = None       # None = follow CHECK_IF_OPEN (config/settings.py). True = check the posting is still live before filling it

# ------------------------------------------------------------------- LinkedIn
AUTO_FIND_LINKS = True    # look for the employer's link on the company's own Greenhouse/Lever/Ashby board first, so LinkedIn is opened less
FIND_LINKS_MAX = 25   # most LinkedIn pages to read per run

LINKEDIN_CLICK_APPLY = True      # opt-in; set False to turn it off
LINKEDIN_CLICK_MAX = 15         # most LinkedIn postings to click through per run
LINKEDIN_CLICK_ATTEMPTS = 3      # tries per posting before it is left for the next run
LINKEDIN_CLICK_DELAY = None      # None = follow PACING. Random pause in seconds between postings, (min, max)
# ---------------------------------------------------------------------- browser
BROWSER = "chromium"   # "firefox" or "chromium"
BROWSER_PROFILE_DIR = PROJECT_DIR / "browser_profile"   # keeps your logins between runs

# ------------------------------------------------------------ several jobs at once
PARALLEL_JOBS = 1  # applications open at once, each in its own terminal + browser window (1 = one at a time)
PARALLEL_PROFILE_DIR = PROJECT_DIR / "browser_profile_workers"   # temporary copies of your profile
HEADLESS = False           # leave False: you need to see and review the form
SLOW_MO_MS = 0             # slow every browser action by this many ms (try 100 to watch it work)
PAGE_TIMEOUT_MS = 30000    # how long to wait for a page to load

# -------------------------------------------------------------------- answers
LEARNED_ANSWERS_FILE = PROJECT_DIR / "data" / "learned_answers.json"  # answers you typed in, remembered
ASK_ABOUT_UNKNOWN = True   # True = a REQUIRED question with no answer rule is a block: the job is parked in a normal run (PARK_BLOCKED), or you are asked in the terminal (--url, --parked)
ANSWER_OPTIONAL_FIELDS = False   # True = fill optional fields too, but only from a rule or a learned answer (never asked, never drafted); False = leave every optional field blank
SALARY_IF_NOT_POSTED = None   # the pay you want, a year. Pay questions get the lowest pay in the posting, or this when it is higher and within the posted range, or when no pay is posted (None = leave the question for you). Jobs whose highest pay is below it are skipped (SKIP_LOW_PAY in config/filter_rules.py). Yours goes in your profile.py
TRAVEL_MAX_PERCENT = None   # most travel to say yes to, e.g. 50 (None = leave travel questions for you). Yours goes in your profile.py
ONSITE_DAYS_MAX = 5        # most onsite days a week to say yes to (0 = leave those questions for you)
DRAFT_FREE_TEXT = True     # True = the local model drafts answers to long "why us?" style questions
FREE_TEXT_MAX_WORDS = 120  # length limit for those drafts
ANSWER_REVIEW = "flag"        # the model re-reads every answer the filler chose and spots wrong ones: "off", "flag" (show them as remarks with the form; they never stop or park a job), "replace" (use the model's suggestion), "ask" (you pick: keep, suggestion or your own)
ANSWER_REVIEW_MAX_FIELDS = 40   # most answers sent to the review per page
DRAFT_SELF_CHECK = True    # True = the model checks each draft against your resume and removes claims the resume does not support

# ------------------------------------------------------------ jobs that need you
PARK_BLOCKED = True   # True = a job that needs you (sign-in, no Apply button, unknown required question) is parked on a saved list and the run moves on; False = pause and ask you instead
NOTIFY_BEEP = False    # one short beep when the program is waiting for you: a question, a sign-in, a form to review (Windows only); a parked job makes no sound
PARKED_AFTER_RUN = "ask"   # when a normal run ends with jobs it parked: "ask" = ask y/n whether to do them now, "auto" = start them with no question, "never" = leave them for apply.py --parked

REMOTE_JOBS = "auto"           # Discord bot: which parked jobs it asks you about. "auto" = all of them, and only the newest run's once a --full-auto run starts; "run" = always only the newest run's; "all" = always all (/show in Discord changes it until the next run)

REMOTE_APPROVAL_MINUTES = 15   # Discord bot: how long a filled form waits for your Approve; no answer = nothing is submitted and the job stays parked

REMOTE_HELP_MINUTES = 30       # Discord bot: how long a form waits while you fix something in the browser (a sign-in, a missing field)

# --------------------------------------------------- unattended mode (apply.py --full-auto)
QUESTION_WAIT_SECONDS = 300   # --full-auto: how long a required question waits for your answer in the terminal; no answer = the job is parked (0 = park at once)
CONTROL_FILE = PROJECT_DIR / "data" / "control.txt"   # one word: run | pause | stop (python -m tools.control)
LOCK_DIR = PROJECT_DIR / "data" / "locks"             # one small file per running program, so runs don't overlap
SCRAPE_EVERY = (60, 360)   # --full-auto: a scrape that finds nothing new waits this many minutes (first number) before the next one, doubling each time up to the second number; new jobs set it back to the first
LOOP_BACKOFF_START_MINUTES = None   # None = the first number of SCRAPE_EVERY
LOOP_BACKOFF_MAX_MINUTES = None     # None = the second number of SCRAPE_EVERY
SCRAPE_MIN_GAP_MINUTES = 15       # a scrape never starts sooner than this after the previous one started
LOOP_STATE_FILE = PROJECT_DIR / "data" / "loop_state.json"   # remembers the wait between restarts (one entry per profile)

# ------------------------------------------- safety rails: the LinkedIn account, daily caps, pauses, the circuit breaker
LINKEDIN_OPENS_PER_CYCLE = (3, 6)   # --full-auto: each cycle (one apply stage of the loop) may open this many, picked at random
LINKEDIN_LONG_PAUSE_CHANCE = None    # None = follow PACING. chance that the pause after a posting is a long one...
LINKEDIN_LONG_PAUSE_SECONDS = None   # None = follow PACING. ...this many seconds (the usual pause is LINKEDIN_CLICK_DELAY)
LINKEDIN_COOLDOWN_MINUTES = None      # None = follow PACING. --full-auto: after a login wall or bot check, wait this long (random), then try the same posting again
LINKEDIN_CHECKS_BEFORE_PARK = None     # None = follow PACING. ...after this many walls on the same posting it is parked and LinkedIn is left alone until the next cycle
JOB_PAUSE_SECONDS = None        # None = follow PACING. --full-auto: random pause after each application (0 = none)
FIELD_PAUSE_MS = None         # None = follow PACING. --full-auto: random pause after each field the filler fills, in milliseconds (0 = none)
SITE_DAILY_CAPS = {}                # the same per site, e.g. {"workday": 20, "icims": 10}
LOOP_BREAKER_FAILURES = 5           # --full-auto: this many failures in a row (scrape crashes, apply stages with trouble) end the run, exit code 1 (None = never)
DAILY_COUNTS_FILE = PROJECT_DIR / "data" / "daily_counts.json"   # today's LinkedIn opens and application counts; starts over at midnight

# ------------------------------------------- submit policy (see docs/applying.md)
AUTO_SUBMIT_SITES = None         # --full-auto with "safe-sites" or "all-sites": which sites may be submitted. None = follow SUBMIT_MODE (safe-sites: greenhouse, lever, ashby; all-sites: those plus workday and generic). A list here wins, e.g. ["greenhouse", "workday"]. A filled job on any other site is "held"
AUTO_SUBMIT_MIN_SCORE = None     # a job below this score is never auto-submitted (it becomes "held" when SUBMIT_MODE is "safe-sites" or "all-sites", otherwise it stays filled, for you). None = the apply minimum score of the run (--min-score)
SUBMIT_CONFIRM_WAIT_SECONDS = 20   # after Submit is clicked: how long to look for a confirmation page (or a problem) before calling it "submitted-unverified"
AUTO_SUBMIT_DRAFTED = False      # --full-auto: False = an answer the model drafted parks the job; True = drafts are accepted
AUTO_TICK_BOXES = ["consent"]    # --full-auto: which REQUIRED checkboxes get ticked. "consent" = ONLY boxes clearly about the privacy policy, terms of use, data processing or permission to be contacted. "attestation" = "I certify", signatures, under penalty. "all" = both. [] = none (those jobs park). Any other box ("I am at least 18", "I am authorized to work") is never ticked: the job parks

from config.profile_loader import apply_overrides  # noqa: E402
apply_overrides(globals())

from config.presets import finish  # noqa: E402
finish(globals())