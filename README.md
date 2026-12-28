# Hanapply

*Hanap* (Filipino for "search") + apply.

Finds jobs, scores how well each one fits your resume using a **local** LLM (Ollama), works out how compatible
you are with each posting, writes a tailored resume and cover letter for the ones worth applying to (including jobs
outside your usual field), and lists them in a spreadsheet you can click through. If you want, it also fills in the
applications in visible browser windows for you to review and submit. Everything runs on your own machine. Nothing
is sent to a cloud model. If you use the Discord bot, the questions, answers and pictures of forms it shows you go through Discord.

```
python find.py                       (semi-auto: this is all you need)
   scrape (LinkedIn, Indeed, optionally freehire)
   -> filter by title / company rules
   -> fetch LinkedIn descriptions (and applicant counts)
   -> filter by years of experience required and by number of applicants
   -> skip reposts (duplicate detection)
   -> score with the local model, blend with a keyword score, apply your calibration
   -> compatibility % (rough, and detailed for jobs at or above MIN_SCORE)
   -> save to SQLite
   -> write a tailored resume + cover letter (.docx) for every job at or above MIN_SCORE
      (standard, bridge or boilerplate, picked per job from its compatibility %)
   -> add each job to profiles/<name>/applications.xlsx
   -> print a summary of what's new and what needs you

python apply.py                      (a separate command you run on purpose)
   -> find the employer's application link, check the posting is still open
   -> fill the form with your documents attached, then STOP (it clicks Submit only when you ask: --submit, Approve in the Discord bot, or SUBMIT_MODE = "safe-sites" / "all-sites" in --full-auto)
   -> add --full-auto to run it as an unattended loop that parks what needs you
```

**Status:** scraping, filtering, duplicate detection, profiles (one per kind of job search), scoring, per-profile
calibration, compatibility percentages, three tailoring modes with bridge lines, the applications spreadsheet, the summary,
application tracking and form filling (Greenhouse, Lever, Ashby, Workday, and a generic filler for other employer
sites) are built. The form fillers were tested on mock pages; check each kind on a real job before trusting it.
LinkedIn Easy Apply and Indeed's own forms are **not** supported (see [Not built yet](docs/reference.md#not-built-yet)).

## Where is everything

| Folder | What is in it |
|---|---|
| `find.py`, `apply.py` | the two commands you run most; they only start the code below |
| `config\` | every setting you can edit |
| `profiles\` | one folder per kind of job search: its settings, resume, documents and spreadsheet |
| `pipeline\` | the steps of `find.py`, in order |
| `scraping\`, `filtering\`, `scoring\`, `jobinfo\` | getting jobs, skipping bad ones, scoring the rest, and facts about one job |
| `documents\` | writing the resume and cover letter |
| `applying\` | filling in applications: `sites\` (each kind of form), `answers\`, `links\` (finding the employer's page), `submit\`, `run\` (the unattended loop) |
| `add_job\` | adding one job from its link |
| `remote\` | the Discord bot |
| `firefox_extension\`, `autofill\` | the Firefox extension that fills the form you have open, and the helper that answers it |
| `still_open\`, `sheet\` | checking a posting is still open, and the spreadsheet |
| `tools\` | the other commands (`python -m tools.NAME`); `profile_tools\`, `settings_tools\` and `rating\` hold the code of the three big ones |
| `db\`, `llm\`, `runtime\`, `console\`, `views\` | shared parts: the database, the local model, locks and logs, what the terminal shows |
| `devtools\`, `tests\` | comparing models, and self-tests |
| `data\` | your database, logs, reports and backups (private) |

A more detailed map is in the [Reference](docs/reference.md#project-layout).

---

## Setup

**Requirements:** Python 3.10+, [Ollama](https://ollama.com) running locally.

```powershell
pip install -r requirements.txt
python -m playwright install chromium      # one time, only for apply.py (BROWSER in config/apply_settings.py)
ollama pull qwen2.5:7b                     # or any model you prefer
```

Updating an existing install? Run `pip install -r requirements.txt` again: it adds the libraries that newer features need. If you use a
`venv`, do it there, and also in any other Python you start the Discord bot with.

**Choose the model.** Set `OLLAMA_MODEL` in `config/settings.py` (default `qwen2.5:7b`). The `OLLAMA_MODEL`
environment variable overrides it for one PowerShell window only (`$env:OLLAMA_MODEL = "qwen3.5:4b"`). If the name
doesn't match something in `ollama list`, every model call fails with `model ... not found (404)`.

**Create a profile and fill in its resume.** Each profile has its own `resume.json`; there is no shared fallback.

```powershell
python -m tools.profile new NAME         # guided setup; writes profiles\NAME\profile.py
# then copy profiles\_generic\resume.json to profiles\NAME\resume.json and fill it in
python -m tools.profile check NAME       # validate it without running anything
```

**Run `python -m tools.doctor`** to check the files, imports, settings, Ollama, the browser, the database and
git. Add `--quick` to skip Ollama, the browser and the database. It changes nothing.

**Log in once for applying:** `python apply.py --login` opens the browser on LinkedIn's sign-in page. Log in by
hand, then press Enter in the terminal. The login is kept in the browser profile folder; the code never sees a
password. (`--login indeed` does the same for Indeed.)

---

## Everyday use

Every command uses `DEFAULT_PROFILE` (`config/settings.py`, now `"admin"`) unless you add `--profile NAME` to it.

`python find.py` finds the jobs and makes their documents. Then choose how to apply; you can mix these:

| You want to | Use | Who presses Submit |
|---|---|---|
| Apply by hand, with the documents ready | `applications.xlsx` | You |
| Fill the form you have open in your own Firefox, also on sites where you have to sign in | [the Firefox extension](#filling-a-form-in-your-own-firefox): `python -m tools.autofill` | You |
| Have the forms opened and filled for you, and watch | `python apply.py --top 3` | You, or the program after you answer `y` (`--url <job link> --submit`) |
| Let it run by itself | `python apply.py --full-auto` | Nobody, until you change `SUBMIT_MODE` |
| Answer its questions from your phone | [the Discord bot](#answering-from-your-phone): `python -m tools.discord_bot` | The program, after you tap Approve |

**Semi-auto (default): the program scrapes, scores, works out compatibility and makes documents; you apply by hand.**

```powershell
python find.py                    # scrape -> filter -> score -> compat -> documents -> spreadsheet -> summary
python -m tools.summary           # what's new and what needs you
python -m tools.show_jobs         # browse scored jobs in the same layout as find.py, with each job's db id (the number tools.track accepts), scrape date and full link
```

Open `profiles\<name>\applications.xlsx`, click through the jobs, apply, and write anything in the `status` column
(applied, rejected, interview...).

**By default the bot fills the forms and stops before Submit.** To have it click Submit, see [Submitting applications](#submitting-applications).

```powershell
python find.py
python apply.py --list       # which jobs can be filled, and which can't and why
python apply.py --top 0      # find employer links without opening any forms
python apply.py --top 3      # fill 3 forms; review each, submit by hand, answer "a"
python -m tools.sheet_sync          # sync the sheet's status and notes with the database (also runs by itself)
python -m tools.summary
```

Both flows check the database **and** the applications list, so a job is never handled twice (see
[Applications list](docs/applying.md#applications-list)).

**Now and then:**

```powershell
python -m tools.rating            # hand-rate 20 jobs to tune the scores (do this early)
python -m tools.rescore --yes     # score stored jobs again after changing a prompt, the model or the resume
python -m tools.recheck_jobs --filters   # no model: filter saved jobs that your current title, company and years rules would skip

python -m tools.recheck_jobs --blockers  # no model: block saved jobs that need a clearance or citizenship, and clear their descriptions
python -m tools.recheck_jobs --availability  # are the saved jobs that have documents still open? marks the closed ones
python -m tools.recheck_jobs --mark URL  # you checked a posting yourself: mark it closed (--as open undoes it)
python -m tools.stats             # what's working: funnel, score vs outcome, breakdowns, trends
python -m tools.track             # where each application stands
python -m tools.doctor       # is everything in place?
```

Every command and flag is listed in [CMDLIST.md](CMDLIST.md).

Runs are **resumable and cheap to repeat**: each job is saved the moment it is scored, jobs already scored, filtered
or marked duplicate are skipped (matched by `job_url`), and Ctrl-C loses nothing. The search itself runs every time,
but only new jobs cost description fetching and model time. Jobs whose scoring failed, or that had no description
yet, are retried on the next run.

**Stopping a run.** Ctrl-C while documents are being made finishes the current job's resume and letter, then stops; the jobs still without
documents are made on the next run.

---

## Full-auto (unattended)

`python apply.py --full-auto` runs without you: it applies to every eligible job, scrapes for more, and repeats
until you stop it. It never asks a question. What it can't do, it **parks** for you. **By default nothing is submitted** (`SUBMIT_MODE = "dry-run"`); see [Submitting applications](#submitting-applications).

```powershell
python apply.py --full-auto                # the loop (Ctrl-C, or the control file, stops it)
python apply.py --full-auto --cycles 0     # apply to what is there, never scrape
python apply.py --parked --list            # jobs waiting for you, and why
python -m tools.control status                  # state of the loop, today's counts, the submit policy
```

- **Pause, resume, stop** from another window by writing `run`, `pause` or `stop` in `data\control.txt`.
- **Safety rails:** a daily ceiling on LinkedIn page opens, random pauses, optional daily caps, and a circuit breaker
  that stops the run after repeated failures. Details: [Applying](docs/applying.md#safety-rails-linkedin-account-caps-pauses-the-circuit-breaker).
- **Checkboxes:** only required boxes clearly about privacy, terms, data processing or being contacted are ticked.
  Anything else parks the job (`AUTO_TICK_BOXES` in `config\apply_settings.py`).
- **Dry-run (the default):** after each job is filled, the program says whether it *would* be submitted (`SUBMIT_MODE = "dry-run"`)
  and shows the count at the end of the run. Details: [Submit policy](docs/applying.md#submit-policy).
- Exit codes: 0 ok, 1 error, 2 another run holds the lock, 3 stopped.

## Submitting applications

The program clicks Submit only when you ask it to, and it records `applied` only after the site's confirmation page is detected.

```powershell
python apply.py --url <job link> --submit   # fill one job, review it, then answer y to click Submit
```

- **`--submit`** asks `Submit this application?` (`y` = click Submit, `n` = not yet, `s` = skip for good). It works on Greenhouse,
  Lever and Ashby, and on Workday and generic sites once the form reaches its last page.
- **Unattended:** set `SUBMIT_MODE = "safe-sites"` in `config\apply_settings.py` and `--full-auto` submits jobs that pass the policy on Greenhouse,
  Lever and Ashby (`"all-sites"` adds Workday and every other site once you trust them; `AUTO_SUBMIT_SITES` picks the sites by hand). A job below
  `AUTO_SUBMIT_MIN_SCORE`, or on another site, is **held**: review it with `--url <job link> --submit`. Start with `"dry-run"` and read a
  few verdicts first.
- **Results:** `applied` = the page confirmed it. `submitted-unverified` = Submit was clicked but nothing confirmed it: check it by
  hand. A bot check, security code or error page parks the job. `submitting` after a crash = check the employer's site or your email.
  What the page showed is saved next to the job's documents as `submit_<date>_<time>.txt` and `.png`.
- Details: [Submit policy](docs/applying.md#submit-policy), [Submitting unattended](docs/applying.md#submitting-unattended-submit_mode--safe-sites-or-all-sites),
  [Submitting one job](docs/applying.md#submitting-one-job---submit).

## Answering from your phone

A job that needs you is parked. Your own Discord bot, running on this computer, shows you its questions, fills
the form with your answers, sends you pictures of it, and submits it only after you tap Approve:

```powershell
python -m tools.discord_bot
```

Set it up once: [Discord bot](docs/discord-bot.md).

---

## Filling a form in your own Firefox

Open a job form, press the extension's button, and it fills the required questions with your rules and saved answers, drafts the long
ones, and attaches the job's resume and cover letter. You check it and submit it yourself. It works while its helper is running:

```powershell
python -m tools.autofill
```

1. Start the helper and leave its window open.
2. Open the job's form in Firefox (sign in first if the site asks), press the extension's button, then **Fill this form**.
3. Answer what has an orange line, and read the drafts, which have a dashed blue line. The popup offers to save your answers for next time.
4. Press Next yourself and Fill again on each page. After you submit, press **I submitted this application** in the popup.

Set it up once: [Firefox extension](docs/firefox-extension.md).

## Drafting one answer

Stuck on a long question while `apply.py` waits? Open a second terminal:

```powershell
python -m tools.draft                  # for the job apply.py has open right now
python -m tools.draft --job <link>     # for any other job: its posting, or the employer's page
```

Paste the question and press Enter on an empty line. Then press `c` to copy the draft, `n` for another one, or type what it should mention or
change. Details: [Applying](docs/applying.md#drafting-one-answer).

---

## freehire

[freehire](https://freehire.me) is a free job aggregator with a public API (no key or account, for personal use).
Add `"freehire"` to `SITES` in `config/settings.py` (or a profile) and `python find.py` searches it alongside the
others, in every place in `LOCATIONS`. Its search results already carry the full description, so no page is downloaded
per job. Extra filters (country, remote, seniority...) go in `FREEHIRE_FILTERS`.

Found a job on freehire yourself? `tools.addjob` takes its link like a LinkedIn or Indeed one:

```powershell
python -m tools.addjob https://freehire.me/jobs/python-developer-acme-1a2b --no-apply
```

Found several? `find.py` scores them all in one run, in place of a search:

```powershell
python find.py --link https://freehire.me/jobs/python-developer-acme-1a2b
python find.py --links-file links.txt      # every freehire job link in the file, any layout
```

A link already in the database is not scored again (`python -m tools.rescore --url <link>` does that).

When you apply, `apply.py` follows freehire's apply link once to find the employer's page. Jobs freehire copied
from LinkedIn lead back there, so they get the same employer-link search as LinkedIn jobs (the company's job board, then the
LinkedIn Apply button). Those copied from Indeed need `--set-url` with the employer's link.

---

## Status sync (sheet and database)

`applications.xlsx` and the database keep the same status for every job, in both directions. Type a status in the
sheet's dropdown and it is saved in the database; what the program does (applying, the availability check,
`tools.track`) is written into the sheet. The `changed_by` column says who made the latest change: `sheet` (you)
or `program`. It runs by itself during `find.py` and `apply.py` (`STATUS_SYNC_AUTO` in `config/settings.py`).

```powershell
python -m tools.sheet_sync               # sync now
python -m tools.sheet_sync --dry-run     # only show what would change
python -m tools.sheet_sync --resolve     # you and the program disagree: compare both sides and choose
```

Details: [Applications list](docs/applying.md#status-sync-sheet-and-database).


## Run log

Every run writes each action to `data\logs\YYYY-MM-DD.log` (one file per day), one line per action:

    [2026-11-30 15:38:02]: PARKED/sign-in needed | job="https://..." | company="Acme"

`HEADER/action`, then `key=value` pairs after each ` | ` (text in double quotes, so a program can read it).
A crash is logged as `ERROR/crash`. Settings: `LOG_ENABLED`, `LOG_DIR`, `LOG_KEEP_DAYS` (older files are deleted at the start of a run).
Filled form answers are logged too, so keep `data\` private.


## Profiles

One profile per kind of job search (software, IT support, accounting...). Each has its own search terms, prompts,
filters, keyword lists, resume, documents, scores, ratings and calibration.

```
profiles\
  _generic\            template and sample resume to copy
  software\
    profile.py         only the settings that differ from config\
    resume.json        this profile's resume (required; there is no fallback)
    applications\      generated resumes and cover letters, one folder per job
    applications.xlsx  your click-through list
data\                  shared: the database, backups, reports, learned_answers.json
```

- **Choosing one:** `--profile NAME` on the command line, or `DEFAULT_PROFILE` in
  `config/settings.py`. Every command takes `--profile`.
- **Managing them:**
  ```powershell
  python -m tools.profile list           # every profile, with its resume and data status
  python -m tools.profile new NAME       # guided setup; can generate the prompts for your field
  python -m tools.profile show NAME      # what it changes, and where each value comes from
  python -m tools.profile check NAME     # validate it (prompts fill in, patterns compile, resume exists)
  python -m tools.profile rename OLD NEW # move the folder and keep its scores, ratings and history
  ```
- **Extending:** `EXTENDS = "software"` in a profile.py lists only the differences from one parent. Several parents
  aren't supported yet. Lists and prompts are replaced whole, not merged.
- **What a profile can't change:** machine-wide settings (database, browser, scraping speed, timeouts, parallel
  jobs...). `python -m tools.profile check NAME` tells you if a profile tries.
- **Per profile:** scores (`job_scores`), hand ratings, calibration and application folders. A job scraped once is
  stored once and scored separately by each profile. **Shared:** the jobs themselves, application tracking
  (`applications`, `tracking`) and `learned_answers.json`.

---

## Documentation

- **[How it works](docs/how-it-works.md)**: filters and how to change them (title, company, years, applicants, duplicates and hard blockers),
  scoring and calibration, the compatibility percentage (including how licenses and certifications are flagged), and the
  tailored documents with their standard, bridge and boilerplate modes.
- **[Applying and tracking](docs/applying.md)**: the applications list, tracking results with `tools.track` and
  `tools.stats`, and `apply.py`: which sites it fills, how it finds the employer's link, the checks before a job is
  offered, and how questions get answered.
- **[Discord bot](docs/discord-bot.md)**: set it up, answer the questions of parked jobs from your phone, approve each form before it is
  sent, and start or stop a run.
- **[Firefox extension](docs/firefox-extension.md)**: fill the form you have open in your own Firefox.
- **[Settings](docs/settings.md)**: what is in each `config/` file, how profile overrides work, and how to change the
  console colors.
- **[Reference](docs/reference.md)**: project layout, the `resume.json` fields, the database tables, and what isn't built yet.
- **[CMDLIST.md](CMDLIST.md)**: every command and flag.

---

## Troubleshooting

- **`[PROFILE] No profile named ...` / `has no resume at ...`:** run `python -m tools.profile list`, create the profile
  with `python -m tools.profile new NAME`, and copy `profiles\_generic\resume.json` to `profiles\NAME\resume.json`.
- **`model 'xxx' not found (404)`:** Ollama doesn't have that model. Run `ollama list`, then set `OLLAMA_MODEL` in
  `config/settings.py` to a name it shows, or `ollama pull` the one you want. An environment variable set in one
  PowerShell window is gone in the next.
- **Stuck on "Scoring job 1" or `timed out`:** the model call is slow or hanging. Check `ollama list` and that the Ollama
  app is running. A timed-out job is saved as failed and retried next run (`python -m tools.rescore --failed-only`).
- **The model is slow / running on the CPU:** run `ollama ps`. If it says CPU, quit Ollama completely (tray icon) and
  start it again; it only detects the GPU at startup.
- **No descriptions / many jobs skipped / HTTP 429:** LinkedIn is rate limiting. The scraper backs off and stops after
  repeated 429s. Wait a while, lower `LINKEDIN_RESULTS_WANTED`, search fewer terms, or run `find.py` less often.
- **Indeed returns odd results or errors:** remove `"indeed"` from `SITES`.
- **freehire finds nothing for a place:** freehire filters by city (the part of each place before the comma).
  Name a wider area in `FREEHIRE_FILTERS` instead, e.g. `{"countries": "us"}` or `{"work_mode": "remote"}`.
- **Fewer jobs than expected:** the applicant filter may be skipping them (look for `[FILTER] ... applicants` lines), or
  they are already in the applications list. Raise `MAX_APPLICANTS` or set it to `None`.
- **No new documents for a job:** it is already in `applications.xlsx`, has a folder, was applied to or closed, or scores
  below `MIN_SCORE`. Delete its row (and folder) to redo it.
- **`[CSV] Could not write ...`:** the file is open in Excel. Close it; the rows are added on the next run.
- **No `applications.xlsx` yet:** it is created the first time any command reads the list (for example
  `python find.py`). If an `applications.csv` is beside it, its rows are imported once.
- **`ModuleNotFoundError: openpyxl`:** `pip install openpyxl`.
- **The Discord bot shows no pictures of the questions, or `No module named 'PIL'`:** the Python that runs `apply.py` has no Pillow. Run
  `pip install -r requirements.txt` in it.
- **A question gets a wrong answer:** `fill_report.txt` in the job's folder says where the answer came from. `rule`: change it in
  `config\answers.py`. `learned`: correct it in `data\learned_answers.json`.
- **No compatibility percentage on a job:** it was scored before the feature, or scored below `MIN_SCORE` (only the
  rough one is computed). Run `python -m tools.rescore --yes`.
- **`ModuleNotFoundError` or "cannot import name":** run `python -m tools.doctor`. Config settings were renamed
  (`DOC_MIN_SCORE`, `APPLY_MIN_SCORE`, `SUMMARY_MIN_SCORE` are now `MIN_SCORE`).
- **`ModuleNotFoundError: docx`:** `pip install python-docx` (not `docx`).
- **`playwright` is not recognized:** use `python -m playwright install chromium`.
- **The browser says the profile is in use:** another window is still open on that profile. Close it.
- **Error naming a file in `config\`:** a prompt or file-name template has a typo. The message lists the placeholders
  you can use.
- **Scores don't look right:** run `python -m tools.rating --report`; weak agreement with you means the prompt or model
  needs work, not just the blend.
- **"employer link not looked up yet" or "none" for a LinkedIn job:** run `python apply.py --login` once, then
  `python apply.py --recheck-links`. If a job still isn't found, run
  `python -m tools.diagnostics.check_linkedin_page <job url>` and read its `Decision:` line. `easy` means Easy Apply, which
  can't be filled.
- **Apply opened but fields are empty:** the site may use a custom form. Check "NEEDS YOUR ATTENTION" and add a rule to
  `config\answers.py` for any question it asks about repeatedly.

---

## Privacy

`data\` (database, reports, learned answers, the Discord bot's token, the Firefox extension's key), `profiles\*\resume.json`, `profiles\*\applications\`,
`profiles\*\applications.csv`, `profiles\*\applications.xlsx` and the browser profile folders hold your personal details and logins. Keep them out of any
public repository. The `.gitignore` should list `data/`, `browser_profile*/`, `profiles/*/resume.json` (with
`!profiles/_generic/resume.json`), `profiles/*/applications/`, `profiles/*/applications.csv`, `profiles/*/applications.xlsx`, `*.sqlite` and
`__pycache__/`; keep the repository **private**. Run `python -m tools.doctor` before you push: its last section
lists any private file that git tracks. If a private file was ever pushed, deleting it later does not remove it from
older commits, so a public repository can still expose it.