[← README](../README.md)

# Settings (the `config/` folder)

**Every editable setting lives in `config/`, and a profile can override most of them.** `profiles\<name>\resume.json`
is the one exception. The code reads these files when it starts, so restart a running script after editing.

## I want to...

Everyday settings sit at the top of each file in `config/`, under an `EVERYDAY SETTINGS` banner. Everything under
`ADVANCED` is usually left alone. You never have to open the files: `python -m tools.settings` shows the everyday ones
and changes them.

**Set up how the program runs, step by step**
`python -m tools.settings wizard` asks about pace and limits, submitting, fresh jobs and open checks, and the answer review and
beeps. Add `--profile NAME` or `--global` to skip the "which one?" question. Enter keeps what is set now, and nothing is written
until you confirm at the end. It never goes past `dry-run` unless you type `YES`. `python -m tools.profile new` offers it too.

**See my settings**

```
python -m tools.settings                      # everyday settings, with where each value comes from
python -m tools.settings show --all           # every setting
python -m tools.settings show --profile NAME  # as that profile sees them
python -m tools.settings explain NAME         # what it does, its default, who sets it, what reads it
```

**Change a setting**

```
python -m tools.settings set MIN_SCORE 7 --profile NAME   # for one profile
python -m tools.settings set MIN_SCORE 7 --global         # for every profile
python -m tools.settings set MIN_SCORE 7 --profile NAME --dry-run   # look first, write nothing
```

It checks the value against the setting's current type and the preset words, refuses settings a profile can't change, and
will not write a file that no longer parses. Restart a running script afterwards.

**Apply to more or fewer jobs / change how fast it goes**: `APPLY_MAX_PER_RUN`, `DAILY_APPLY_CAP`, `PACING`
(`"cautious"`, `"normal"`, `"fast"`).

**Turn Submit on or off**: `SUBMIT_MODE` (`"off"`, `"dry-run"`, `"safe-sites"`, `"all-sites"`). `"dry-run"` fills the form and stops.
This is about `--full-auto` runs: a form you approve in the [Discord bot](discord-bot.md) is sent whatever it says.

**Change what gets searched**: `SITES`, `SEARCH_TERMS`, `LOCATION`, `RESULTS_WANTED`, `HOURS_OLD`.

**Search several places**: list them in `LOCATIONS` (for example `["Norfolk, VA", "Lomita, CA"]`); each is searched and the results merged. Each job remembers which place found it and is applied to with the first address listed for that place under `contact.addresses` in resume.json (`{"Lomita, CA": [{"address": "...", "zip": "..."}]}`; only the first entry is used, so reorder the list to switch). A place with no addresses listed uses the contact's own address. For one run only: `python find.py --location "Austin, TX"` (repeat it for several places).

**Change when a job counts as too old**: `STALE_AFTER_DAYS`. One setting: older jobs get no new documents and are not applied to.

**Change how hard it checks a posting is still open**: `CHECK_IF_OPEN` (`"off"`, `"basic"`, `"thorough"`).

**Find out why a job was skipped**

```
python -m tools.settings why "Senior Data Engineer" --company "Acme Staffing" --text "posting text"
```

It walks the filter stages in order and names the setting that stopped the job. `--profile NAME` uses that profile's rules.
The detailed compatibility check (stage 4) is not run by `why`.

**Skip more (or fewer) titles, companies or experience levels**: `BLOCKED_TITLE_WORDS`, `BLOCKED_COMPANIES`, `MAX_MIN_YEARS`
in `config/filter_rules.py`. A list set in a profile replaces the default list.

## Which value wins

Highest first:

1. **A command-line flag** for that run (`--min-score`, `--days`, `--top`, `--profile`...).
2. **The active profile's `profile.py`.** A profile that `EXTENDS` another beats its parent. A list or dict set in a
   profile **replaces** the whole list in `config/`; it is not added to it. (A profile that sets `BLOCKED_TITLE_WORDS`
   no longer uses the default list at all.)
3. **An environment variable**, where one exists (`OLLAMA_MODEL`, `JOBS_DB`). A profile's `OLLAMA_MODEL` still beats it.
4. **The value in `config/`.**

Machine-wide settings (files, database, browser, timeouts, the LinkedIn daily limits) can't be changed by a profile. They are listed
as `LOCKED` in `config/profile_loader.py`. To see what a profile changes and where each value comes from:
`python -m tools.profile show NAME`.

## Presets

A preset is one word that stands for a group of detailed settings. The detailed settings are `None` in `config/`, which means
"follow the preset"; a value you write there (or in a profile) wins for that one setting. `config/presets.py` shows exactly
what each word sets, and you can edit it.

| Setting | Words | What it controls |
|---|---|---|
| `PACING` | `"cautious"`, `"normal"`, `"fast"` | Pauses between postings, fields and applications, and the wait after a LinkedIn wall (`config/apply_settings.py`). `"normal"` is what the program always did. |
| `SUBMIT_MODE` | `"off"`, `"dry-run"`, `"safe-sites"`, `"all-sites"` | Whether `--full-auto` clicks Submit, and on which sites (`config/apply_settings.py`). `"dry-run"` is the default. |
| `CHECK_IF_OPEN` | `"off"`, `"basic"`, `"thorough"` | How hard it checks that a posting is still open (`config/settings.py`). `"basic"` is what the program always did. |

`STALE_AFTER_DAYS` is the one setting for "is this job too old": a job scored longer ago than this gets no new documents and is not
applied to. `SCRAPE_EVERY = (60, 360)` is the first and longest wait between scrapes in `--full-auto`.

**Renamed settings.** A profile that still uses an old name keeps working; the value moves to the new name and a note is printed.
`DOC_WINDOW_DAYS` and `APPLY_WINDOW_DAYS` are now `STALE_AFTER_DAYS`; `DEFAULT_RESULTS_WANTED` and `DEFAULT_HOURS_OLD` are
`RESULTS_WANTED` and `HOURS_OLD`; `AUTO_SUBMIT` is `SUBMIT_MODE` (`"on"` became `"safe-sites"`).

| File | What's in it |
|---|---|
| `config/settings.py` | `DEFAULT_PROFILE`, `MIN_SCORE`, `STALE_AFTER_DAYS`; file locations; what to search (`SITES`, `SEARCH_TERMS`, `LOCATION`, `LOCATIONS`, `RESULTS_WANTED`, `HOURS_OLD`, `FREEHIRE_FILTERS`); the model, timeouts and temperatures; scraping delays and rate-limit backoff; description fetching (`DESCRIPTION_FETCH_ATTEMPTS`, `RATE_LIMIT_BACKOFF_SECONDS`, `RATE_LIMIT_STOP_AFTER_JOBS`); availability (`CHECK_IF_OPEN` and the settings it fills in: `CHECK_AVAILABILITY`, `CHECK_AVAILABILITY_OTHER_SITES`, `AVAILABILITY_RECHECK`, `AVAILABILITY_RECHECK_DAYS`, `AVAILABILITY_ASK`); document options (`MAKE_DOCS`, `MAX_DOCS_PER_RUN`, `MAX_PROJECTS`, `FONT`, greeting and sign-off); file name templates; score blending and rating options (`DEFAULT_MODEL_WEIGHT`, `MIN_RATINGS`, `FULL_TRUST_RATINGS`); compatibility (`COMPAT_DETAIL`, `HARD_REQ_CAP`, `HARD_REQ_KINDS`, `DROP_ON_MISSING_KINDS`); tailoring (`TAILOR_MODE`, `TAILOR_AUTO_BRIDGE_BELOW`, `TAILOR_AUTO_BOILERPLATE_BELOW`, `MAX_BRIDGE_LINES`, `REVIEW_BRIDGES`); the applications list (`CSV_LOG`, `CSV_FORMAT`, and `CSV_LOG_PATH`, which isn't in the file: add it to move the list); status sync (`STATUS_WORDS`, `STATUS_SYNONYMS`, `STATUS_SYNC_AUTO`); summary options; the applicant filter (`MAX_APPLICANTS`, `KEEP_UNKNOWN_APPLICANTS`); stopping a run (`STOP_FETCH_THEN_SCORE`); run log (LOG_ENABLED, LOG_DIR, LOG_KEEP_DAYS)|
| `config/apply_settings.py` | which jobs to apply to (`APPLY_MAX_PER_RUN`); `ENABLED_SITES`; the browser (`BROWSER`, `BROWSER_PROFILE_DIR`, `HEADLESS`, `SLOW_MO_MS`, `PAGE_TIMEOUT_MS`); `PARALLEL_JOBS`; `CHECK_STILL_OPEN`; form filling (`AUTO_ADVANCE`, `MAX_FORM_PAGES`, optional `WORKDAY_*` and `GENERIC_*` overrides); link finding (`AUTO_FIND_LINKS`, `LINKEDIN_CLICK_*`); answers (`ASK_ABOUT_UNKNOWN`, `SALARY_IF_NOT_POSTED`, `TRAVEL_MAX_PERCENT`, `ONSITE_DAYS_MAX`, `DRAFT_FREE_TEXT`, `FREE_TEXT_MAX_WORDS`, `LEARNED_ANSWERS_FILE`); the Discord bot (`REMOTE_JOBS`, `REMOTE_APPROVAL_MINUTES`, `REMOTE_HELP_MINUTES`); unattended mode (QUESTION_WAIT_SECONDS); `LOCK_DIR`; `BROWSER_MINIMIZED` (--full-auto only); `PACING` and the safety rails (`LINKEDIN_DAILY_MAX`, `LINKEDIN_OPENS_PER_CYCLE`, `LINKEDIN_COOLDOWN_MINUTES`, `JOB_PAUSE_SECONDS`, `FIELD_PAUSE_MS`, `DAILY_APPLY_CAP`, `SITE_DAILY_CAPS`, `LOOP_BREAKER_FAILURES`); the submit policy (`SUBMIT_MODE`, `AUTO_SUBMIT_SITES`, `AUTO_SUBMIT_MIN_SCORE`, `AUTO_SUBMIT_DRAFTED`, `AUTO_TICK_BOXES`); the `--full-auto` loop (`SCRAPE_EVERY`, `SCRAPE_MIN_GAP_MINUTES`, `LOOP_STATE_FILE`) |
| `config/answers.py` | the rules that answer form questions from `resume.json` (what an answer can be is listed at the top of the file; `"@ASK"` leaves a question to you or your saved answer), and `NEVER_ANSWER` |
| `config/filter_rules.py` | blocked title words (seniority, job types), staffing agencies to skip, MAX_MIN_YEARS, SKIP_LOW_PAY, clearance / citizenship patterns |
| `config/keywords.py` | `SKILL_ALIASES` and `COMMON_TERMS` for keyword matching; optional `CASE_SENSITIVE_TERMS` |
| `config/job_notes.py` | the special notes (contract, part-time, travel, on-call, sponsorship...) flagged in rating cards |
| `config/writing_style.py` | the tailoring, cover-letter, bridge and boilerplate prompts, style rules, truthfulness rules, and the AI-phrasing patterns to catch |
| `config/theme.py` | how the terminal looks: `CONSOLE_COLORS`, `CONSOLE_TAG_COLORS`, `CONSOLE_COLOR`, `CONSOLE_LINKS` |
| `config/prompts.py` | the prompts the model scores jobs and extracts requirements with |
| `config/profile_loader.py` | picks and applies the active profile (not a settings file) |

Prompts are Python format strings with `{placeholders}` (listed in a comment above each one). A typo gives an error
that names the file, the prompt and the allowed placeholders. Setting precedence: `config/` defaults, then the
profile's parent, then the profile.

## Console colors

Colors only appear in a terminal, never when `NO_COLOR` is set. `CONSOLE_COLOR` in `config/theme.py` forces them on or off, and `CONSOLE_LINKS` controls the clickable "open posting" link (otherwise the full URL is shown).

To change a color:

1. `python -m console.demo --colors` lists the color names (add `all` for the numbers 0-255).
2. In `config/theme.py`, edit `CONSOLE_COLORS` (parts of the output) or `CONSOLE_TAG_COLORS` (the `[TAG]` labels). A value is a name, a number 0-255, or `"#rrggbb"`. `"auto"` (suitability, compat) means green / yellow / gray by how high the number is.
3. `python -m console.demo` prints a sample of every kind of output so you can check the result without running the pipeline.

A line you delete from either dictionary falls back to its default. A profile can override them like any other setting.

The job block starts with a header: title, then company and location, then `suitability` (the 0-10 score), `compat` (the detailed percentage; the rough one only when there is no detailed one), the site, the documents mode and the pay. A hard requirement you don't meet is shown as `✗ blocker` under it, and a required license or certification you don't list as `⚠ license`. The lines below only add what the header doesn't say: `about`, `requires`, `has`, `gaps`, `notes` and the link. A requirement you're missing is listed once, under `gaps`.
