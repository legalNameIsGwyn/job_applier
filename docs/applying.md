[← README](../README.md)

# Applying and tracking

## Applications list

`profiles\<name>\applications.xlsx` is the list you click through. One row per job that has documents:

`job_url, score, compat_pct, title, folder, status, company, location, mode, date, last_checked`

- **Sorted every time it is written:** newest date first, then jobs with no `status`, then highest `score`, then
  highest `compat_pct`. Jobs with a `status` sit at the bottom of their date. Sorting by hand in Excel is undone on
  the next write.
- **Links:** `job_url` links to the posting and `folder` links to that application's folder. The links are rewritten
  automatically the first time any command reads the sheet after you move the project.
- A job already in the file is never added again. A job in the list is never redone, even if you delete its folder;
  delete its row to redo it.
- `status` is yours. Write anything (applied, rejected, interview, skip). **Any non-blank status counts as handled**,
  so auto-apply skips that job.
- A job that has a folder but no row (made before the list existed) gets its row added on the next run, with the
  mode left blank.
- The compat column is the detailed percentage, or the rough one if there is no detailed one. `score` and
  `compat_pct` are stored as numbers.
- Close the file in Excel before a run, or the new rows are added on the next run. `CSV_LOG = False` turns the list
  off. To move it, add a `CSV_LOG_PATH = "..."` line to `config/settings.py` (it isn't there by default).
- **File type:** `CSV_FORMAT = "xlsx"` (default) or `"csv"` in `config/settings.py`. With `"csv"` you get
  `applications.csv` instead (same sorting, no links). The first time the `.xlsx` is read, an existing
  `applications.csv` beside it is imported once and left untouched.
- `python -m tools.sheet_sync` syncs the `status` and `notes` columns with the database in both directions (see
  [Status sync](#status-sync-sheet-and-database) below). `--dry-run` shows what would change.
- `last_checked` is the date the availability re-check last got an answer for the job (added to older files automatically). A re-check
  that finds a job closed writes `closed` into a **blank** `status` only; `python -m tools.recheck_jobs --mark URL` does the same by hand.
- Documents are not made for jobs that are already in the list, that the bot applied to, or that it found closed.

---

### Status sync (sheet and database)

The sheet's `status` column and the database hold one shared status per job. Three columns are involved:

| Column | What it holds |
|---|---|
| `status` | One word from the dropdown (`STATUS_WORDS` in `config/settings.py`): `applied`, `screening`, `interview`, `offer`, `rejected`, `ghosted`, `withdrawn`, `skipped`, `closed`, `parked`, `held`, `submitting`, `submitted-unverified`, `other`. Blank = nothing yet. |
| `changed_by` | `sheet` if you made the latest change by hand, `program` if it came from `apply.py`, the availability check or `tools.track`. Filled in by the sync; don't type in it. |
| `notes` | Your own text. Anything you type in `status` that isn't on the list is saved as `other` and the text moves here. `STATUS_SYNONYMS` maps old wording (`auto-applied`) to a word. |

- **When it runs:** at the start and end of `find.py` and `apply.py` (`STATUS_SYNC_AUTO = False` turns that off) and
  whenever you run `python -m tools.sheet_sync`. Close the file in Excel first; if it is open, the database is still
  updated and the sheet is updated on the next sync.
- **What follows what:** a status you set in the sheet is also written to `tracking.stage` and `applications.status`
  (`applied` and the stages after it set both; `skipped`, `closed` and `parked` set `applications.status`; `other` and
  blank touch neither). `opened` (a form opened but not finished) shows as blank.
- **Conflicts:** if you and the program both changed a job since the last sync, nothing is overwritten. The summary
  and the run say so; `python -m tools.sheet_sync --resolve` shows both values and who changed what, and you keep the
  sheet's, the database's, or decide later. The sheet's change time is when a sync first saw it, because Excel doesn't
  record when you typed.
- **Profiles:** the status is shared. A change in one profile's sheet reaches another profile's sheet the next time
  that profile syncs (a run or `python -m tools.sheet_sync --profile NAME`).
- **History:** every change is kept in the `status_history` table. `python -m tools.track show <job>` prints it.
- **Deleting a row** still means "redo this job" and never changes the database.
- **Clearing a status cell** clears the shared status, but the older tables keep what they hold (an `applied` or
  `closed` application still keeps the job from being offered again).

**Statuses added for auto-submit.** `held` = the form was filled but the submit policy said not to submit it (for example the score is below the floor); you can submit it yourself. `submitting` = the program was about to click Submit when a run ended; check the employer's site or your email, then set `applied` or `skipped`. `submitted-unverified` = Submit was clicked but no confirmation page was recognised; check it, then set `applied`. These show in `tools.summary` under NEEDS YOU and in your sheet's status dropdown.

## Tracking applications and results

`apply.py` logs an application as soon as you answer `a` (I submitted it). Everything after that is recorded
with `tools.track`. Stages: `applied` -> `screening` -> `interview` -> `offer`, or an ending: `rejected`, `ghosted`,
`withdrawn`.

```powershell
python -m tools.track                          # active applications (same as: list)
python -m tools.track list --all               # include rejected / ghosted / withdrawn
python -m tools.track list --stale 14          # applied 14+ days ago with no answer
python -m tools.track show acme                # stage history, contact, dates, notes
python -m tools.track add acme --date 11/03    # you applied outside the tool
python -m tools.track interview acme --date 11/12 --note "technical, 45 min"
python -m tools.track note acme "Decision by Friday"
python -m tools.track contact acme --name "Sam Lee" --email sam@acme.com
python -m tools.track followup acme +7         # reminder in 7 days
python -m tools.track sync                     # start tracking jobs already marked "applied"
```

A job can be named by its `#`, its URL, or part of the company or title. Dates accept `2026-11-09`, `11/09`, `today`,
`tomorrow` and `+7`. Due follow-ups and applications with no answer for 14+ days appear under "NEEDS YOU" in
`tools.summary`.

```powershell
python -m tools.stats                          # all time
python -m tools.stats --days 30
python -m tools.stats --section funnel,score   # funnel | score | breakdown | trends
```

Funnel: scraped -> scored -> good matches -> applied -> heard back -> interview -> offer. Score vs outcome shows answer
and interview rates by score band. With only a handful of applications the percentages are noisy; `tools.stats` says so.

`tools.summary` shows what's new, the best matches, how many jobs are ready to apply to and why the rest can't be, and
what needs you. `find.py` prints it at the end of every run (`SUMMARY_AFTER_RUN`). It only reads the database;
`--html` also saves a report under `data\reports\`.

---

## Applying (`apply.py`)

Opens each application in a visible browser window, attaches this job's resume and cover letter (making them first
if needed), fills every field it has an answer for, and **stops before Submit**, so you review and send each one. It clicks Submit only
when you ask for it: `--submit` for one job, or `SUBMIT_MODE` for `--full-auto` (both below). It never asks for, reads or
stores a password.

```powershell
python apply.py --parked                       # open the jobs set aside because they needed you, best score first
python apply.py --parked --list                # just show them
python apply.py --list                         # which top jobs can be filled, and which can't and why
python apply.py --top 3                        # fill the 3 best
python apply.py --url "<job url>"              # one job already in the database
python apply.py --min-score 6 --days 30        # change who qualifies for this run
python apply.py --parallel 1                   # one window at a time, with your real browser profile
python apply.py --include-opened               # also offer jobs you opened but didn't finish
python apply.py --set-url "<job url>" "<employer application url>"   # give a link by hand
python apply.py --recheck-links                # search again for jobs marked "no link found"
python apply.py --login                        # log in to LinkedIn by hand, once (or: --login indeed)
```

Defaults for count and age come from `config\apply_settings.py` (`STALE_AFTER_DAYS` in `config\settings.py` is 7: the same window documents use, so a job too old for one is too old for both); the score cutoff is `MIN_SCORE`. Jobs with a status in
`applications.xlsx` are never offered (naming one with `--url` still works).

**Several at once.** The terminal where you ran the command only shows a short summary. Up to `PARALLEL_JOBS`
applications open at once, each in its own terminal window and its own browser window, using a temporary copy of your
saved browser profile (one profile can't be open in two browsers at once). In each window, check the form, fix what is
listed under NEEDS YOUR ATTENTION, press Submit yourself, then answer `a` (I submitted it), `s` (skip for good),
`r` (it isn't finished: keep filling) or Enter (not yet). Because the copies are deleted afterwards, an account you create on a site inside one of these windows
(a Workday account, for example) is not kept: create it once with `python apply.py --url <job> --parallel 1`.

**Checking the result of a submit (applying/submit/page_evidence.py).** After Submit is clicked the program looks at the page and decides:
confirmed (the form is gone and the page says the application was received: only this becomes `applied`), problem (a bot check,
an emailed security code, or new error messages: the job is parked, the application was most likely not sent) or unverified
(anything else: recorded as `submitted-unverified` for you to check). Every submit saves `submit_<date>_<time>.txt` and a `.png`
screenshot in the job's application folder. To teach it a real confirmation page, add its wording to `CONFIRM_TEXT` in
`applying/submit/page_evidence.py`. `SUBMIT_CONFIRM_WAIT_SECONDS` (default 20) is how long it looks before giving up.
Self-test: `python -m tests.submit_outcome`

The terminal output is colored like `find.py` (same header and palette). Each filled field shows where its answer came from: green = rule, blue = learned, orange = drafted by the model (read it), gold = answered by you, gray = left blank. Every question for you starts with a gold ▶. Colors turn off when output is piped to a file; change them with `CONSOLE_COLORS` in `config\theme.py`.

### Unattended mode (`--full-auto`)

`python apply.py --full-auto` never asks you anything: a job that needs you is parked (see
`python apply.py --parked`) and the run moves on. It can't be combined with `--login`, `--parked`
or `--parallel` above 1. Every run ends with an exit code, also logged as `RUN/end`:

| Code | Meaning |
|---|---|
| 0 | finished, or nothing to do |
| 1 | error (crash, or refused to start) |
| 2 | another run holds the lock |
| 3 | stopped by you (Ctrl-C or the control file) |

**Questions.** When a required question has no answer rule, `--full-auto` asks in the terminal and waits
`QUESTION_WAIT_SECONDS` (300). Your answer is used and saved to `learned_answers.json`; no answer parks the job with the
question saved, so you can answer it later with `python apply.py --parked`. With no terminal (a scheduled task) it
parks at once. Other blockers (sign-in, no Apply button, a bot check) always park at once.

**Filled, not submitted.** With the default `SUBMIT_MODE = "dry-run"`, a form that is filled with nothing left for you is
recorded as `filled` and its page is closed; nothing is submitted. (`"safe-sites"` and `"all-sites"` do submit: see
[Submitting unattended](#submitting-unattended-submit_mode--safe-sites-or-all-sites).) A page that says the posting is closed, a filler that stopped early, or fields that need
you (required checkboxes, legal attestations) park the job instead. `--include-opened` offers `filled` jobs again.

**One run at a time.** A `--full-auto` run takes a lock (a small file in `data\locks\`) and refuses to start while any other
run is going; while it runs, `apply.py` and `find.py` refuse to start (exit code 2). `--list` and `--set-url` never
need the lock. A lock left behind by a crash or reboot is detected and removed by the next run.

**Pause, resume, stop.** From another terminal: `python -m tools.control pause | resume | stop | status`. A pause waits
before the next job (the browser stays open); a stop finishes the job it is on, then ends the run (exit code 3).
`status` shows the control word, what is running and the last log lines; `unlock` removes a lock file left by a run
that is really gone. The same thing is a one-word file, `data\control.txt` (`run`, `pause` or `stop`), if you prefer to
edit it by hand. Ctrl-C still works.

**The loop.** `--full-auto` keeps going: it applies to every ready job (pass after pass, until one handles nothing),
then runs a scrape (the same as `python find.py`), then applies again. A scrape that finds nothing new makes the next one
wait the first number of `SCRAPE_EVERY` (60 minutes), then double each time up to the second (360); new jobs set it back.
A scrape never starts sooner than `SCRAPE_MIN_GAP_MINUTES` (15) after the previous one. The wait is saved per profile in
`data\loop_state.json` (shown by `tools.control status`), so a restart does not scrape again at once. A job whose filling
crashes is parked as `error while filling`; 3 crashes in a row (browser or internet trouble) end that pass, and the loop
waits like it does for "nothing new" before trying again. `--cycles N` ends the run after the Nth scrape (and the apply
stage after it); `--cycles 0` never scrapes. `--full-auto` can't be combined with `--include-opened`. Pause, resume and stop
work while it waits.

**Minimized browser.** In a `--full-auto` run the browser window starts minimized (`BROWSER_MINIMIZED = True` in
`config/apply_settings.py`; Chromium only, attended runs always open normally). Chromium is also told not to slow down
a minimized window. The run log's `BROWSER/open` line says `minimized=True` or `False`. If a filler misbehaves while
minimized, set it to `False`.

**The run log.** Every filler action is logged under its own header: `WORKDAY`, `LINKEDIN` (link finding), `ATS` (company 
job-board lookups), `BROWSER`, `BUDGET` and `PACING` (daily counts and pauses),`POLICY` (checkbox decisions), `SUBMIT` 
(the dry-run verdict) and `LOOP`. Each field is logged with its label, the answer and where the answer came from, so 
`data\logs\<date>.log` shows exactly what was filled.

### Safety rails (LinkedIn account, caps, pauses, the circuit breaker)
Your LinkedIn account is real, so every page the program opens in your logged-in browser is counted. The counts are in
`data\daily_counts.json` and start over at local midnight; `python -m tools.control status` shows them.

- **Daily ceiling.** `LINKEDIN_DAILY_MAX = 35` pages a day, for every profile and every run together, attended or not
  (`None` = no limit). Retries count; each page open counts once. At the ceiling, jobs wait for their employer link until tomorrow.
- **Per cycle.** In `--full-auto` each cycle (one apply stage of the loop) may open `LINKEDIN_OPENS_PER_CYCLE = (3, 6)` pages,
  picked at random, so the opens are spread over the day instead of arriving in a burst.
- **Pauses.** Between LinkedIn postings: `LINKEDIN_CLICK_DELAY`, and now and then (`LINKEDIN_LONG_PAUSE_CHANCE`, 20%) a long
  one (`LINKEDIN_LONG_PAUSE_SECONDS`). In `--full-auto` also `JOB_PAUSE_SECONDS = (15, 60)` after each application and
  `FIELD_PAUSE_MS = (150, 700)` after each field. `(0, 0)` turns a pause off. There are no random clicks or mouse moves.
- **Login wall or bot check** (`--full-auto`). The program waits `LINKEDIN_COOLDOWN_MINUTES` (random; `PACING` sets it, 20 to
  60 minutes on `"normal"`; pause and stop work while it waits), then tries the **same** posting again. After `LINKEDIN_CHECKS_BEFORE_PARK = 3` walls on that posting it
  is parked as "bot or human check" and LinkedIn is left alone until the next cycle. A wall that needs a person (a
  verification) will not clear by waiting: sign in by hand with `python apply.py --login`, then run again. Attended
  runs keep the old behavior: the first wall ends the lookups.
- **Caps (optional).** `DAILY_APPLY_CAP` (default `None`) and `SITE_DAILY_CAPS` (e.g. `{"workday": 20}`) limit how many jobs are
  filled or applied to per day, per profile. A job held back by a cap stays a candidate for tomorrow. `--url` ignores the caps.
- **Circuit breaker** (`--full-auto`). `LOOP_BREAKER_FAILURES = 5` failures in a row (a scrape that crashes, or an apply stage with
  browser or internet trouble) end the run with exit code 1 and `LOOP/circuit open` in the log. A scrape that works starts the
  count over. A single crashed scrape is retried after the usual backoff. `None` turns the breaker off.
- `AUTO_FIND_LINKS` is now on: the company's own job board is searched first, so LinkedIn is opened less.

### Submit policy
These settings (`config/apply_settings.py`) decide what `--full-auto` may tick and submit. Start with `"dry-run"`, which shows what
the program would do before you allow it. Attended runs are never changed by any of them.

- **`AUTO_TICK_BOXES = ["consent"]`** says which *required* checkboxes `--full-auto` ticks. `"consent"` = **only** boxes clearly
  about the privacy policy, terms of use, data processing or permission to be contacted. A box the program can't identify
  (for example "I am at least 18", "I am authorized to work") is **never** ticked, whatever the setting: the job parks as
  "required checkbox, left for you". `"attestation"` = legal statements (words like certify, signature, attest, declare, under penalty,
  false statements, perjury). `"all"` = both. `[]` = tick nothing, so every job with a required box parks. A box that isn't ticked is
  left for you, as before. A box the site already ticked is left alone. Optional boxes are never touched. Every box ticked is
  logged (`FORM/ticked`, with its label) and listed in the fill report as `ticked`, so you can check what was agreed to for you.
- **`SUBMIT_MODE = "dry-run"`** (`"off"` | `"dry-run"` | `"safe-sites"` | `"all-sites"`). After each job is filled, the program works out whether it
  *would* submit it and why not, and shows it on screen, in the job's `fill_report.txt` (`Submit:` line), in the run log
  (`SUBMIT/verdict`) and as a count at the end of the run ("1 would be submitted and 2 held"). The job is recorded as `filled`
  either way in `"dry-run"`. `"off"` skips all of this. `"safe-sites"` and `"all-sites"` submit for real: see "Submitting unattended" below.
- **`AUTO_SUBMIT_MIN_SCORE = None`**: a job below this score is held (still filled, left for you). `None` = the minimum score of the
  run (`--min-score`).
- **`AUTO_SUBMIT_DRAFTED = False`**: an answer the local model drafted parks the job, because you should read it first. `True`
  accepts drafts in `--full-auto` (attended runs always flag them).
- A job that needs you for any other reason (a question with no answer, a box you didn't allow, a form that stopped early) is
  parked as before; it never gets a verdict. `python -m tools.control status` shows the current policy on its `submit` line.

### Submitting unattended (`SUBMIT_MODE = "safe-sites"` or `"all-sites"`)

Set `SUBMIT_MODE = "safe-sites"` in `config/apply_settings.py` (or a profile) and `--full-auto` clicks Submit itself. Try `"dry-run"` first and
read a few verdicts. `"safe-sites"` submits only Greenhouse, Lever and Ashby; `"all-sites"` adds Workday and `"generic"` (every other site) once you have watched them fill well.
To choose the sites yourself, set `AUTO_SUBMIT_SITES` (for example `["greenhouse", "workday"]`); a list there wins over the mode. A filled job on any other site is `held` ("site not in
`AUTO_SUBMIT_SITES`"), so you can review and send it yourself.

- A job that needed you for any reason (no answer, an unticked box, a draft you must read) is parked before this step, as before.
- Score below `AUTO_SUBMIT_MIN_SCORE` (or the run's `--min-score`): not submitted, recorded as `held` with the reason as its note.
  Open it with `python apply.py --url <job link> --submit` when you want to send it.
- Otherwise the same engine as `--submit` clicks the single Submit button and reads the page. `applied` only when the page confirms;
  `submitted-unverified` when nothing confirms (check it); a bot check, security code or error parks the job.
- A stop or pause (`python -m tools.control stop|pause`) is checked right before the click, never after it.
- A crash mid-click leaves the job as `submitting`; it is never retried automatically. Check it by hand.
- The end-of-run line counts submitted, unconfirmed, held and not-submitted jobs. Confirmed jobs also start tracking, like `applied`.

### Submitting one job (`--submit`)

`python apply.py --url <job link> --submit` fills the form as usual, then asks `Submit this application?` (`y` clicks Submit, `n` leaves it open, `s` skips the job for good). It works on Greenhouse, Lever and Ashby, and on Workday and generic sites once the form reaches its last page (the Review page or the final page). If the run stopped earlier, it is left open for you as before. You answer `y` for every job, so `AUTO_SUBMIT_SITES` does not apply here. It can't be combined with `--parked`, `--list` or `--full-auto`.

- It finds the button by its words (`Submit`, `Submit application`) and clicks nothing else. A last page whose button says `Finish`, `Send` or `Review` is not clicked: the job is parked as `Submit button not found`. No button, several buttons or a disabled button: nothing is clicked and the job is parked as `Submit button not found`. In the [Discord bot](discord-bot.md#when-it-cant-tell-which-button-is-submit) you can then pick the right button from pictures.
- The job is recorded as `submitting` before the click, so a crash can't leave it looking untouched.
- Afterwards the page is read. `applied` is recorded only when the page says the application was received. If nothing confirms it, the job is `submitted-unverified` (check it by hand). A bot check, a security-code request or an error page parks the job (you are asked first whether you finished it yourself).
- What the page showed after Submit is saved in the job's application folder as `submit_<date>_<time>.txt` and `.png`.
- `SUBMIT_CONFIRM_WAIT_SECONDS` in `config/apply_settings.py` is how long it waits for the confirmation.

### Jobs that need you (parked jobs)

**What happens to a parked job:** it is saved on the parked list (the `applications` table, status `parked`, with the
reason and how many times it has parked) and is not offered again in a normal run. A run ends with a PARKED block:
how many jobs were set aside, why, and how many are waiting in total. Jobs you name with `--url` and the old
`--parallel` windows ask you in the terminal instead of parking. If a Workday or generic page has fields the tool
couldn't fill, it stops on that page and hands over to you at the review prompt instead of parking.

When a job can't go on without you (no Apply button, a sign-in page, a required question with no answer), the
tool parks it, prints `[PARKED 3/12] Job title - Company: reason`, and moves on to the next job. A parked job makes no sound.
It never tries to get past a bot check. You can answer its questions from your phone,
and approve the filled form there: [Discord bot](discord-bot.md).

**Its questions are saved too.** The page is filled to the end first, so a parked job keeps every question that needs you on it, not
only the first. Answers the model drafted are kept in full for you to read. `--parked` lists them before it opens the
job. Self-test: `python -m tests.parked_questions`


| Setting (`config/apply_settings.py`) | What it does |
|---|---|
| `PARK_BLOCKED = True` | Park blocked jobs. `False` = pause and ask you in the terminal, as before. |
| `NOTIFY_BEEP = False` | One short beep when the program is waiting for you (Windows only): a form question in `--full-auto` (during the wait) or in `--url` / `--parked` runs, `Submit this application?` in `--submit`, the "review the form and submit it yourself" prompt, a sign-in or "no form found" pause, `--login`, and `Do the N parked jobs now?` after a run. Parked jobs don't beep. |
| `PARKED_AFTER_RUN = "ask"` | After a normal run that parked jobs: `"ask"` asks y/n whether to do them now, `"auto"` starts them with no question, `"never"` leaves them for `--parked`. Only the jobs parked in that run are offered. |

Code: `applying/park_reasons.py` (the `Blocked` signal and the park-or-ask decision) and `applying/run/notify.py`
(the notifier; add your own handler with `register()`). 
`apply.py --parked` opens each parked job fresh, best score first (`--top` caps how many; `--url <job>` picks one).
It checks the posting is still open (closed ones leave the list) and uses the saved link. Blockers ask you in the terminal
instead of parking again. At the review prompt: `a` = I submitted it, `s` = skip for good (both leave the list), `r` = keep filling from this page,
Enter = not yet (it stays parked). Ctrl+C stops and leaves the rest parked.

**Old parked jobs.** At the start of every `--parked` run, a job parked longer than `STALE_AFTER_DAYS` is checked
(closed ones leave the list) and scored again. If it now scores below `MIN_SCORE` (or `--min-score`) it is marked
`skipped` and leaves the list. `--parked --list` never does this.


### Which sites get filled

| Kind | How |
|---|---|
| Greenhouse, Lever, Ashby | Fills the form on the page |
| Workday | Walks the wizard: "Autofill with Resume", each page, Save and Continue where nothing needs you, stops at Review. Needs an account per employer: the first time, the tool pauses so you sign in or create it.
- **Apply button:** waits for Workday's Apply control, accepts links, buttons or other tags acting as buttons (ignoring cookie/privacy/"Apply Manually" items), falls back to the posting's `/apply` address, and finally pauses so you can click it yourself. |
| Generic (`applying/sites/generic_site.py`) | iCIMS, Taleo, SuccessFactors, SmartRecruiters, Workable, BambooHR, Jobvite, Breezy, Recruitee, Oracle, UKG, Paylocity, ADP, JazzHR, Rippling, Teamtailor, and **any other employer career page**. Best effort: presses Apply if the form isn't on the page, pauses when the site asks you to sign in, clicks only Next / Continue (`GENERIC_AUTO_ADVANCE`, at most `GENERIC_MAX_STEPS` pages), and stops when only Submit / Finish / Review is left |
| Job boards (ZipRecruiter, Glassdoor...) | Skipped: not application pages. Use `--set-url` with the employer's link |
| LinkedIn Easy Apply, Indeed's own forms | Not supported |

**Getting to the form.** If the page shows only the job description, its Apply button is pressed: one that says "Apply", "Apply now",
"Apply for this position" or the like, also when the site builds it from other tags or puts it in a frame. A new tab it opens is followed.

Every filler pauses when a page has fields that need you instead of moving on. Each site type is a switch in
`ENABLED_SITES`. `linkedin` (Easy Apply) and `indeed` have no filler yet, so those jobs are listed as "can't be filled" whichever way they are set.

### Finding the employer's link

Most jobs come from LinkedIn, which hides the employer's link from logged-out visitors. In order, the tool tries:

1. **The link saved at scrape time** (`apply_url`), or the job's own URL when it is already a supported application page.
2. **Reading the LinkedIn Apply button.** With the saved, logged-in browser profile it opens the job page and reads the
   button's address, which wraps the employer's URL. It only works for jobs whose Apply button is an external link;
   "Easy Apply" jobs are recognized and skipped. It runs when `LINKEDIN_CLICK_APPLY = True`, is capped at
   `LINKEDIN_CLICK_MAX` jobs per run (and by the daily ceiling, see "Safety rails"), pauses `LINKEDIN_CLICK_DELAY` seconds between jobs, and stops at the first login
   wall. `python apply.py --top 0` runs just this step. LinkedIn forbids automation, so keep it low volume.
3. **The company's public job board** (`applying\links\company_boards.py`), when `AUTO_FIND_LINKS = True`. It looks for the same
   job on the company's public Greenhouse, Lever or Ashby board and returns nothing when it isn't sure.
4. **By hand** with `--set-url`.

freehire jobs whose apply link leads to LinkedIn go through the same steps, and count toward the same LinkedIn limits.

Whatever it finds is saved once per job. A lookup that fails is tried up to `LINKEDIN_CLICK_ATTEMPTS` times (3), then left for the next run. Easy Apply jobs are marked as such and listed as "can't be filled". Other jobs with no link are marked "none" and not searched again until you run `--recheck-links`.

### Checks before a job is offered

- **Still open:** `CHECK_STILL_OPEN` (follows `CHECK_IF_OPEN` unless you set it) checks the posting is still live (Greenhouse, Lever, Ashby and Workday job APIs,
  LinkedIn's public page, or the page text) and records closed ones as `closed` so they aren't offered or given
  documents again. An unclear result counts as open. Scripts, styles and comments in a page are ignored when looking
  for "no longer accepting applications" text.
- **Already handled:** a job with an application row (applied, skipped, closed) or a `status` in the applications list is skipped.
- **Filters:** jobs your current filter rules would skip (blocked titles and companies, years of experience) are left out of each run, even if they were scored before you added the rule. `python -m tools.recheck_jobs --filters` marks them filtered for good.

### Jobs that need a sign-in

You sign in to employers' sites yourself; the program never types a password. Those jobs are **not opened**: a
run puts them on the parked list, and Discord gives you what you need to apply yourself. A job counts when:

- its site is in `SIGN_IN_SITES` (`config\apply_settings.py`; Workday, which wants an account for each employer)
- it met a sign-in page before, or another job on the same site did (all of schooljobs.com, for example)
- you marked it: `python -m tools.signin mark JOB` (`unmark` takes it back; `python -m tools.signin` lists them and the sites)

When a job in Discord turns out to need a sign-in, it is set aside at once instead of waiting for you.

In Discord they come when no other job is left, or after `/show sign-in jobs`. You get the application page and the posting as links,
the resume and cover letter (a button makes them when there are none), and your answers to copy. `answers.txt` has all of them with your
work history. Your social security number is never in it. Apply in any browser, then tap **I applied** or **It's closed**.

**Sites that stop bots.** Tap **I'll send it myself** in Discord: under a job, on a page that needs you (a bot check after Submit, for
example) or under the filled form. The window closes, nothing is submitted, and you get the same links, documents and answers as for a
sign-in job, at once. Such a job is never opened again, not by a run and not by `--sign-in`.

The program also remembers the **site**. After a bot check there, or a job of its own you chose to send yourself, its other jobs are
not opened either: they go to you in Discord the same way, after every other job. A page that checks for bots before the form
(Cloudflare's "Just a moment", "Access denied", "verify you are human", a CAPTCHA where the form should be) counts as a bot check, not as
"form not found". A check that goes by itself within a few seconds is waited for. The program never tries to solve one.
`python -m tools.signin` lists the sites. To let the program try one again: `python -m tools.signin clear icims.com`. Its other jobs
come back; one that met the check or that you chose to send stays yours. Boards many employers share (Greenhouse, Lever, Ashby) are never
remembered as a whole.

To have the program fill one after all: `python apply.py --sign-in` (jobs not on the parked list yet) or
`python apply.py --parked --sign-in`. It opens them in its own window. At the sign-in page, sign in **in the program's browser window**, which it brings to the front. Signing in in Firefox or on your phone
doesn't help: the program's browser has its own cookies. The terminal shows you the page's address, then you press Enter,
and it fills the rest. The window stays signed in for a while, so that employer's next job may need nothing.

When a page asks for nothing but your **email address** before the form, the program types it and presses Continue (or Next, Apply, Sign in).
If a form follows, it fills it. If a password follows, the job counts as one that needs a sign-in. If the site emails you a code, it waits
for you to type it. It doesn't press a button that makes an account, and where you must agree to something first, it types the email and
leaves the rest to you. Self-test: `python -m tests.email_step`

### Answering questions

**Required and optional questions.** A box without a normal label counts as required when the site's styling marks the text before it
as required, for example with a drawn `*`. A **required** question with no rule, learned answer or draft **parks the job**
in a normal run (see "Jobs that need you"); with `--url` or `--parked` you are asked in the terminal and the answer is
remembered. **Optional** fields are never asked and never drafted: with `ANSWER_OPTIONAL_FIELDS = True` they are
filled only when a rule or a learned answer exists, and with `False` every optional field is left blank.
The one exception is a phone box that already holds only a country code (`+1`): your number is always added.

**Required marks, Yes / No buttons and city lookups.** A question counts as required when its `*` is text or is drawn by
the page's styling (Ashby), or when the label says so in words ("First Name (required)"). Boxes that only say "First" and "Last"
under the title "Name" get your name; under another title, such as a reference's, you are asked. Yes / No questions shown as two buttons are answered like any other choice, and you are asked
when no rule covers them. One question answered by ticking one of several boxes (Ashby's "How did you hear about us?") is read
as one question too, and the box that fits is ticked. In a city lookup only your city in your own state is picked; if it isn't offered, you are asked.

**Popups.** When a popup covers the page in a `--parked` or `--url` run, you see its text and buttons and pick the one to
press. Answer `y` to "Always press" and it is pressed for you from then on, on that site, also in `--full-auto`. Be sure
before you do that with a consent popup: it agrees for you every time. Other runs leave an unknown popup alone; if the form
can't be reached, the job is parked with the popup's text in the reason. Cookie banners are closed with reject or close,
never accept. Sign-in boxes, bot checks and buttons such as Submit are never pressed. Your choices are in
`data\popups.json`; see, add, remove or test them with `python -m tools.popups`. Self-test: `python -m tests.popups`

**It stopped too early?** If you still see a Continue button or more pages, answer `r` at the last question instead of `a`.
The program looks at the page you are on and keeps filling, page after page, then asks the last question again. Go to the
right page in the browser first if you need to. Answers and files that are already there are kept, including ones you fixed
by hand. If it doesn't know which button goes on, it lists the page's buttons and you pick one (buttons that send the
application are never listed). `r` works in every run where you are asked, also with `--submit` and in the separate windows.

**Pay, onsite work and past employers.** These depend on the job as well as on you. When the answer isn't clear, the question is
yours. Self-test: `python -m tests.job_answers`

| Question about | Answer |
|---|---|
| Desired pay | The lowest pay in the posting. When `SALARY_IF_NOT_POSTED` (a year) is higher and within the posted range, that instead: $19 - $23 per hour with 45000 ($21.63 an hour) gives $22. Also when no pay is posted. A job whose highest pay is below it is skipped, when scraping and when applying (`SKIP_LOW_PAY` in `config/filter_rules.py`); "from $17" names no highest pay, so it is kept. Changed to per hour or per year when the question asks for that |
| Working onsite | Yes, up to `ONSITE_DAYS_MAX` days a week. A question that names a place is about the commute, so it is yours |
| Having worked there before | Yes when the company is in your resume's `experience`, otherwise No |
| Being a U.S. person | Yes when `work_authorization` in `resume.json` says citizen, permanent resident or green card |
| Travel | Yes, up to `TRAVEL_MAX_PERCENT` of the time, or that percentage when the question asks how much |
| Non-compete agreements | A fixed answer near the top of `config\answers.py`. Check that it is true for you |

`SALARY_IF_NOT_POSTED` and `TRAVEL_MAX_PERCENT` start as `None`, which leaves those questions for you. Set yours in your `profile.py`, which
stays out of git.

**The same question more than once.** When a form asks one question several times (for each job, say), each one is a question of its
own. Your answer to one isn't used for the others, and isn't remembered for other jobs.

**Reason for leaving** comes from `reason_for_leaving` of that job in `resume.json`. Which job is meant is read from the question or
from what is filled in next to it. A job you still have, a job without a reason, or an unclear one is left for you. No reason is
ever made up.

**Address boxes that suggest addresses.** Your own address is picked only when a suggestion is exactly that. Otherwise it stays as
typed, and if the site refuses that, the box is yours.

Self-test for these: `python -m tests.missed_questions`

**School questions.** Your school comes from the first entry under `education` in `resume.json`. Long dropdowns show only
the first names, so the program types your school to look it up ("St." and "Saint" count as the same). If it isn't listed,
it picks "Other"; with no "Other" either, the question is yours.

**Degree, major and dates.** These come from the same entry: `degree` ("Bachelor of Science in Computer Science - Cum Laude"
gives the degree and the major) and `years` ("08/2020 - 07/2024"). Start and end dates are used only in the form's education
block, right after School, Degree or Major. An end date, or a separate month or year box, anywhere else (a job, for example)
is never filled from a rule or an earlier answer, and what you type there is not remembered.

**Forms that change while being filled.** Some sites read your resume and then rebuild the form, which wipes it. The
program notices, lists the boxes again, puts the answers back and goes on. If the form never settles, the boxes that are
left are listed under "NEEDS YOUR ATTENTION". Self-test: `python -m tests.form_filling`

**Work history.** Blocks with an employer, title, dates, duties and reason for leaving are filled from `experience` in
`resume.json`, one block per job, newest first; the form's "Add Work Experience" button is used for the next ones. A job you
still have gets no end date. A reason for leaving is only filled when that job has `reason_for_leaving`; otherwise you are
asked. Nothing in a block is made up or remembered. Self-test: `python -m tests.work_history`

A saved social security number is typed as 123-45-6789, or without dashes when the form says so. Logs, reports and the
answers in Discord show it as hidden; the picture of the form still shows what the form shows.

Rules in `config\answers.py` (filled from `resume.json`), then answers you typed before (`data\learned_answers.json`,
shared by all profiles), then long "why us?" questions drafted by the local model (read them; they're flagged), then
it asks you in the terminal and remembers the answer. Gender, race, veteran, disability, nationality, sexual orientation
and transgender questions are answered from the `self_identification` block of `resume.json`, or "decline" if it's
empty. Start-date and notice-period questions are answered "Immediately" / "None" (edit the lists in
`config\answers.py`); date pickers are left for you. LinkedIn questions use `contact.linkedin`. Legal attestations,
signatures and consent checkboxes are **never** filled for you. A required
field that no rule can fill is listed under "NEEDS YOUR ATTENTION".

**Relocating, and questions about a place.** "Are you willing to relocate?" is only answered with an answer you saved for that question;
otherwise it is left for you, and the model never drafts one. The same goes for yes/no questions about a city, state or country ("Do you
live in the city of ...?"). "City", "State", "Location" and "Where are you located?" still get yours, from `contact.location`, and "Country"
gets United States. "Are you authorized to work in this country?" is answered from the work authorization rules, which are about the U.S.: a question about work rights or a visa for another country,
or a job in one, is left for you. In your own rules, the answer `"@ASK"` does this for any question.

After each job, the tool adds what it filled in to `fill_report.txt` in that job's application folder: every field, the value typed, where the answer came from (rule, learned, draft or asked), and the fields that still needed you. Each run adds a dated section at the bottom. The file holds your real answers, so it stays in the private applications folder.

Street address, zip and county come from `contact.address`, `contact.zip` and `contact.county`; "recent job title" and "recent employer" come from the first entry in `experience` (put the newest job first). Long free-text drafts are checked against your resume by a second model pass, which removes the sentences the resume doesn't support; `DRAFT_SELF_CHECK` in `config\apply_settings.py` turns that off.

### Drafting one answer
`python -m tools.draft`, in a second terminal, drafts an answer to any question you paste. It uses the job `apply.py` has open right now (it asks
which one when there are several) and that run's profile. `--job LINK` names another job: one in your database, a LinkedIn, Indeed or freehire
link, or the employer's own page. A job you don't have is only read, not saved. If its page can't be read, you are asked for the title and company.

It writes from your resume and the posting only, and takes out claims your resume doesn't back up. What you type about yourself after a draft
counts as true, so type only true things. It never touches the form: copy the answer, read it, and paste it. The open job is read from the run log, so
with `LOG_ENABLED = False` use `--job`. Self-test: `python -m tests.draft`

### The answer review (`ANSWER_REVIEW`)
After each form page is filled, the local model re-reads every answer the filler chose (from a rule, a learned answer or a draft)
next to the question, your resume and the posting. It lists the ones that are clearly wrong: an option that doesn't mean what your
facts say, a value that contradicts your resume, a claim the resume doesn't support, or a required question left blank that your
resume answers. One model call per page. Answers you typed yourself are not second-guessed. If the review fails (model down), the
form carries on without it. `ANSWER_REVIEW` in `config\apply_settings.py` says what happens to each problem:

| Value | What happens |
|---|---|
| `"flag"` (default) | Shown under REMARKS as `review: ...`, with the suggestion; nothing is changed. A remark never stops or parks a job, also with `--full-auto`. |
| `"replace"` | The model's suggestion is put in the field (shown as source `review`). A problem with no usable suggestion is flagged instead. |
| `"ask"` | You are asked for each one: Enter keeps the answer, `y` uses the suggestion, or type your own. With `--full-auto` it behaves like `"flag"`. |
| `"off"` | No review. |

For choice questions the suggestion must be one of the form's own options. `ANSWER_REVIEW_MAX_FIELDS` (40) caps how many answers go in one call.
The review is a second opinion from a small model: it can miss a wrong answer or object to a right one, so read the form before you submit.

### Diagnostics

```powershell
python -m tools.diagnostics.check_linkedin_page <linkedin job url>            # what the Apply button is, and what the tool would do
python -m applying.links.company_boards "Company" "Job title" "City, ST"       # look for the job on the company's public board
```

`check_linkedin_page` prints a `Decision:` line (`direct`, `easy`, `apply` or `none`) and the visible buttons. It saves a
screenshot, which can show your Messaging dock, so look before sharing it.
