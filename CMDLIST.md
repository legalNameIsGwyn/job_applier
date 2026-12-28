# Hanapply: Command Reference

Run everything from the project root (the folder that holds `find.py`). Settings live in `config\`; each profile overrides them in
`profiles\<name>\profile.py`, and its resume is `profiles\<name>\resume.json`. **`find.py` only takes
`--profile`, `--location`, `--link` and `--links-file`**, so change what else it searches, scores and generates in `config\settings.py` (or the profile).

Only `find.py` and `apply.py` run as scripts. Everything else runs as a
module from the project root: `python -m tools.summary`, `python -m documents`.

## Choosing a profile
Every command takes `--profile NAME`.


| Command                                  | What it does                                                               |
| ---------------------------------------- | -------------------------------------------------------------------------- |
| `python -m tools.profile list`           | Every profile, with its resume and data status                             |
| `python -m tools.profile new NAME`       | Guided setup; writes `profiles\NAME\profile.py`                            |
| `python -m tools.profile show NAME`      | What it changes, and where each value comes from                           |
| `python -m tools.profile check NAME`     | Validate it (prompts, patterns, resume, licenses) without running anything |
| `python -m tools.profile rename OLD NEW` | Move the folder and keep its scores, ratings and history                   |

## Daily use
| Command | What it does |
|---|---|
| `python find.py` | Scrape LinkedIn/Indeed, filter (blockers are removed before any model call), score with Ollama, save, write resume + cover letter for the best matches, then print the summary |
| `python find.py --link URL` | The same steps for a freehire job you found yourself (`https://freehire.me/jobs/...`) instead of a search. Repeat it for several jobs |
| `python find.py --links-file FILE` | The same for every freehire job link in a text file (any layout, e.g. one per line) |
| `python -m tools.summary` | What's new, what's ready to apply to, and what needs you (including jobs parked because they needed you). Counts are for the active profile |
| `python -m tools.show_jobs` | Top scored jobs |
| `python apply.py --list` | Which top jobs can be filled, and which can't and why |
| `python apply.py --top 3` | Fill the 3 best applications in the browser (you press Submit; add `--submit` with `--url` to have it clicked for you) |
| `python apply.py --url <job link> --submit` | Fill one job, then click Submit for you when you answer `y` (any site once the form reaches its last page) |
| `python -m tools.track` | Where each application stands |
| `python -m tools.autofill` | The helper for the Firefox extension: fills the form you have open when you press its button, attaches or makes the job's documents, drafts long answers, and never submits it. Ctrl-C stops it ([set it up](docs/firefox-extension.md)) |
| `python -m tools.draft` | Drafts an answer to a question you paste, for the job `apply.py` has open in its other window. `--job LINK` = another job (a link, number or company); `--note "..."` = what to mention; `--words N` = the most words. You copy the answer yourself |
| `python apply.py --sign-in` | Open the jobs that need you to sign in, in the program's window (add `--parked` for the parked ones). Elsewhere they are never opened: `/show sign-in jobs` in Discord gives you the links |
| `python -m tools.signin mark JOB` | Mark a job as needing a sign-in (`unmark`, or no command to list them) |
| `python -m tools.stats` | What's working: funnel, score vs outcome, breakdowns, trends |
| `python apply.py --full-auto` | Unattended loop: never asks, parks what needs you; applies, scrapes, repeats until you stop it |
| `python apply.py --full-auto --cycles 1` | The loop, ending after 1 scrape (`--cycles 0` = apply to what is there, never scrape) |

While `find.py` runs, each job gets `[FILTER] Checking job: …` and then `Removed: …` (with the reason) or `Accepted: …`.
A job removed for a clearance or citizenship requirement (in its title, or in its description) is saved with status `blocked`, the reason and no description.
A posting LinkedIn says is closed is saved with status `closed` and no description. After scoring, a `RE-CHECK` step asks each saved job that has documents
whether it is still open (`[AVAILABILITY] Checking n/N`, with the link). Indeed jobs are read in a browser for the "expired" banner, only once they are `INDEED_STALE_DAYS` (14) days old. Jobs it can't check are left for you if `AVAILABILITY_ASK = True`: each link opens in your browser and you answer
`o` (open), `c` (closed), `b` (reopen the link), `s` (skip) or `q` (stop).

## Viewing jobs: `tools.show_jobs`
| Flag | Meaning |
|---|---|
| `-n N` | Show N jobs (default from settings) |
| `--bottom` | Lowest scores instead of highest |
| `--min-score X` / `--max-score X` | Only scores in that range |
| `--days D` | Only jobs scraped in the last D days |
| `--hide-zero` | Hide auto-rejected (score 0) jobs |
| `--failed` | Only jobs whose scoring failed |
| `--full` | Include the job description |

## Summary and stats
| Command | Meaning |
|---|---|
| `python -m tools.summary --days D --top N --min-score X` | Window, number of best matches and score cutoff (defaults in `config\settings.py`) |
| `python -m tools.summary --html` | Also save `data\reports\summary_<date>.html` and open it |
| `python -m tools.stats --days D` | Only the last D days |
| `python -m tools.stats --section funnel,score,breakdown,trends` | Only the sections you list |

## Re-scoring (uses the model): `tools.rescore`
| Flag | Meaning |
|---|---|
| *(none)* | Re-score every scored job (asks to confirm) |
| `--failed-only` | Only jobs whose scoring failed |
| `--include-filtered` | Also re-check filtered jobs against the current rules |
| `--include-unscored` | Also score jobs this profile has never seen (for example ones another profile scraped) |
| `-n N` / `--limit N` | At most N jobs |
| `--url URL` | Just one job |
| `-y` / `--yes` | Don't ask for confirmation |

## Checking saved jobs (no model): `tools.recheck_jobs`
| Command | Meaning |
|---|---|
| `python -m tools.recheck_jobs` | Lists the available checks |
| `python -m tools.recheck_jobs --filters` | Lists saved jobs the current title, company and years rules would skip (grouped by rule, with links), asks, then marks them `filtered`. No model. Jobs you have an application for are skipped |
| `python -m tools.recheck_jobs --filters --show-all` | List every job, not just the first 15 per group |
| `python -m tools.recheck_jobs --filters -y` | Don't ask for confirmation |
| `python -m tools.recheck_jobs --blockers` | Lists saved jobs that need a clearance or citizenship (grouped, with links), asks, then marks them `blocked` and clears their descriptions. Jobs you have an application for are skipped |
| `python -m tools.recheck_jobs --blockers --show-all` | List every job, not just the first 15 per group |
| `python -m tools.recheck_jobs --blockers -y` | Don't ask for confirmation |
| `python -m tools.recheck_jobs --availability` | Asks each saved job that has documents whether it is still open and marks the closed ones. No model; ignores `AVAILABILITY_RECHECK_DAYS`; with `AVAILABILITY_ASK` on, it then opens the ones without a clear answer one by one |
| `python -m tools.recheck_jobs --mark URL [URL ...]` | You checked the posting yourself: mark it closed (database and applications list). A job you applied to is never changed |
| `python -m tools.recheck_jobs --mark URL --as open` | Undo a closed mark |

## Rating and calibration: `tools.rating`
| Flag            | Meaning                                              |
| --------------- | ---------------------------------------------------- |
| *(none)*        | Rate a batch of jobs you haven't rated yet           |
| `-n N`          | Jobs per batch                                       |
| `--rerate`      | Go back over ratings you already gave                |
| `--latest-only` | Tune using only this batch of ratings                |
| `--all-ratings` | Tune using every rating (overrides the setting)      |
| `--report`      | Show the current calibration and exit                |
| `--reset`       | Delete this profile's ratings and fits (asks you to type RESET) |

## Documents: `python -m documents`

| Command | Meaning |
|---|---|
| `python -m documents --top N` | Resume + cover letter for the top N scored jobs |
| `python -m documents --url URL` | One job already in the database |
| `python -m documents --top N --min-score X` | Score cutoff (default 6) |
| `python -m documents --top N --days D` | Only jobs scored in the last D days |
| `python -m documents --top N --force` | Regenerate even if the folder exists |
| `python -m documents --url URL --mode auto\|standard\|bridge\|boilerplate` | Choose the tailoring mode for one job |
| `python -m documents --url URL --mode bridge --suggest-bridges` | Accept, edit or skip each bridge line first |
| `python -m documents --url URL --bridges-only` | Only show the proposed bridge lines |

Output goes to `profiles\<name>\applications\<company>_<title>_<hash>\` (resume, cover letter, `notes.txt`).

## Applying: `apply.py`
| Flag | Meaning |
|---|---|
| `--list` | Show what would be filled; open nothing |
| `--top N` | At most N jobs this run (`--top 0` only looks for employer links) |
| `--min-score X` / `--days D` | Who qualifies for this run |
| `--url URL` | One job already in the database |
| `--parallel N` | Applications open at once (`1` uses your real browser profile) |
| `--include-opened` | Also offer jobs you opened but didn't finish |
| `--set-url JOB_URL APPLY_URL` | Give a job's employer link by hand |
| `--recheck-links` | Search again for jobs marked "no link found" |
| `--login` / `--login indeed` | Log in to LinkedIn (or Indeed) by hand, once |

## Popups: `tools.popups`
| Command | Meaning |
|---|---|
| `python -m tools.popups` | The popups it knows how to answer |
| `python -m tools.popups check URL` | Open the page hidden and say what it would do with each popup (presses no popup button). `--apply` presses the page's Apply button first |
| `python -m tools.popups add "words on it" "Button"` | Press that button whenever a popup has those words (`--site jobs.example.com` = only there) |
| `python -m tools.popups remove N` | Forget number N |

## See and change settings: `tools.settings`

| Command | What it does |
|---|---|
| `python -m tools.settings` | The everyday settings, with their values and where each comes from (default, profile, preset) |
| `python -m tools.settings show --all` | Every setting, grouped by file. Add `--profile NAME` for one profile |
| `python -m tools.settings explain NAME` | What a setting does, its default, whether a profile can change it, which profiles set it, which code reads it |
| `python -m tools.settings wizard` | Guided setup of how the program runs (pace and limits, submitting, fresh jobs, answer review and beeps). Asks which profile, shows what will change, writes nothing until you confirm. Also offered at the end of `profile new`. Real submitting needs you to type YES |
| `python -m tools.settings set NAME VALUE --profile NAME` | Change it for one profile (writes `profiles\NAME\profile.py`) |
| `python -m tools.settings set NAME VALUE --global` | Change the shared default for every profile (writes `config\`) |
| `python -m tools.settings set ... --dry-run` | Show the change without writing it |
| `python -m tools.settings why "Job title" --company X --text "posting text"` | Why a job would be skipped, and which setting did it (`--profile NAME` uses that profile's rules) |

## Pause, resume, stop: `tools.control`
| Command | Meaning |
|---|---|
| `python -m tools.control pause` | The run waits before its next job |
| `python -m tools.control resume` | It carries on |
| `python -m tools.control stop` | It finishes the current job, then ends (exit code 3) |
| `python -m tools.control status` | Control word, what is running, last log lines |
| `python -m tools.control unlock` | Remove lock files left by a run that is gone (asks first) |

## Answer parked jobs from your phone: `tools.discord_bot`
Setup and how it works: [docs/discord-bot.md](docs/discord-bot.md)

| Command | Meaning |
|---|---|
| `python -m tools.discord_bot` | Runs the bot until Ctrl-C: asks you about one parked job at a time. When you tap Fill, it fills the form in a terminal window of its own (Ctrl-C or Stop ends it), waits where a page needs you, can draft an answer for you to use or edit (**Draft it for me**, with a note from you if you like), shows you the page's buttons with numbers when it can't tell which one is Submit, and sends you pictures of it; it is submitted only if you tap Approve within `REMOTE_APPROVAL_MINUTES` |
| `/start` (in Discord) | Starts `apply.py --full-auto` in its own terminal window, with a Stop button in Discord. Ctrl-C in that window stops it too. Options: `profile`, `jobs` (= `--top`), `scrape` (No = `--cycles 0`) |
| `/stop` (in Discord) | Stops the form being filled at once. Otherwise the run finishes the job it is on, then ends |
| `/status` (in Discord) | What is running, today's counts and whether it may submit |
| `/next` (in Discord) | Shows the current job again, or brings back the ones you set to Later |
| `python -m tools.discord_bot --setup USER_ID CHANNEL_ID` | Says who may use it and where it posts (`data\discord.json`). The bot's token goes in `data\discord_token.txt` |
| `python -m tools.discord_bot --check` | Signs in, checks it can see and post in the channel, and stops. Posts nothing |
| `/show` (in Discord) | Which jobs it asks about until the next run: `this run` or `all jobs` (`REMOTE_JOBS` sets what a run does) |
| `/parked` (in Discord) | Every parked job, and what it waits for |
| `/indeed` (in Discord) | Goes through Indeed jobs without an employer's link, one at a time: it prepares the documents and answers, you apply on Indeed and tap what happened. Options: `profile`, `jobs` |

## Tracking: `tools.track`
`<job>` can be the job's number, its URL, or part of the company or title. Dates: `2026-11-09`, `11/09`, `today`, `tomorrow`, `+7`.

| Command | Meaning |
|---|---|
| `python -m tools.track` or `python -m tools.track list` | Active applications |
| `python -m tools.track list --all` | Include rejected / ghosted / withdrawn |
| `python -m tools.track list --stage interview` | One stage only |
| `python -m tools.track list --stale 14` | Applied 14+ days ago with no answer |
| `python -m tools.track show <job>` | Stage history, contact, dates, notes |
| `python -m tools.track add <job> [--date D]` | You applied outside the tool |
| `python -m tools.track screening\|interview\|offer\|rejected\|ghosted\|withdrawn <job> [--date D] [--note "..."]` | Move to that stage |
| `python -m tools.track stage <job> <stage>` | Same as the shortcuts above |
| `python -m tools.track note <job> "text"` | Add a note |
| `python -m tools.track contact <job> --name "..." --email "..."` | Save a contact |
| `python -m tools.track schedule <job> <date>` | Interview date |
| `python -m tools.track followup <job> <date>` | Follow-up reminder (shows in the summary) |
| `python -m tools.track sync` | Track jobs already marked "applied" |

## Add a job from its link: `tools.addjob`

Takes a LinkedIn, Indeed or freehire job link, adds the job to your database under the active profile (`--profile NAME`), makes its resume
and cover letter, and applies. Steps: check the link, read the posting, score it, show which of your filters would have skipped it,
make the documents, apply.

| Command | What it does |
|---|---|
| `python -m tools.addjob URL` | The whole thing, with you at the keyboard: like `apply.py --url URL --submit` (you answer questions and confirm Submit) |
| `python -m tools.addjob URL --mode auto` | Nothing is asked; your `SUBMIT_MODE` decides about Submit (like `apply.py --url URL --full-auto`) |
| `python -m tools.addjob URL --no-apply` | Stop after scoring and making the documents |
| `python -m tools.addjob URL --read-only` | Only read the posting and show it (saves nothing) |
| `python -m tools.addjob URL --check` | Only check that the link is usable (no network) |
| `python -m tools.addjob URL --again` | Go on even if you already applied to this job |
| `python -m tools.addjob URL --ignore-filters` | Go on past filter hits and a low score without asking (they are still shown) |

Your filters don't block a job you chose yourself: a hit (blocked title, clearance, too many years, low score, same job as one you
already have) is shown and you're asked "Continue anyway?". Saying no marks the job `skipped`. With `--mode auto` the job is set aside on
the parked list instead; carry on with it later using `python apply.py --parked --url URL`.
A job already in your database with a score is reused, not read and scored again. On a LinkedIn 429 it waits and retries like the scraper does (`RATE_LIMIT_BACKOFF_SECONDS`, `DESCRIPTION_FETCH_ATTEMPTS`). Indeed is read in the saved browser, so close any
`apply.py` window first. Exit codes: 0 done, 2 link or posting unusable, 3 stopped on purpose, 4 parked.

## Maintenance
| Command | Meaning |
|---|---|
| `python -m jobinfo.duplicates` | Mark duplicate postings already in the database (`--dry-run` to look first) |
| `python -m tools.sheet_sync` | Sync the `status` and `notes` columns of `applications.xlsx` with the database, both ways (`--dry-run` to look first) |
| `python -m tools.sheet_sync --resolve` | Compare and choose where you and the program both changed a job's status |
| `python -m tools.reset_data db` | Empty the jobs database (backup copy first) |
| `python -m tools.reset_data docs` | Move application folders into an archive folder |
| `python -m tools.reset_data all` | Both |
| `python -m tools.reset_data <what> --dry-run` | Preview only |
| `python -m tools.reset_data <what> -y` | Skip the confirmation |
| `python -m tools.reset_data db --profile NAME` | Clear only that profile's data |
| `python -m tools.reset_data db --profile-all` | Clear every profile's data |
| `python -m tools.reset_data db --ratings` | Also delete hand ratings and calibration |
| `python -m tools.reset_data db --no-backup` | Skip the database backup |
| `python -m tools.doctor` | Check files, imports, settings, Ollama, the browser, the database and git (`--quick`, `--no-ollama`, `--no-browser`) |
| `python -m tools.legacy.migrate_old_db` | Copy a database from the old single-table layout into the current one |

## Diagnostics
| Command | Meaning |
|---|---|
| `python -m tools.diagnostics.check_linkedin_page <linkedin job url>` | What the Apply button is and what the tool would do (`--headless` hides the window) |
| `python -m applying.links.company_boards "Company" "Job title" "City, ST"` | Look for the job on the company's public Greenhouse / Lever / Ashby board |

### Model tester
Compare how different Ollama models write resumes and cover letters (more tests coming).
`python -m devtools.model_test docs --profiles NAME [NAME...] --models MODEL [MODEL...] --url JOB_URL`
Use `--posting-file FILE.json` for postings you provide (see `devtools/model_test/example_postings.json`), `--repeat N` to see how much one model varies, `--run NAME` to resume.
Results: `data/model_tests/<run>/`. Your jobs database and ratings are never touched.

Compare how models score postings: `python -m devtools.model_test score --profiles NAME --models M1 M2 --url JOB_URL`
(job score, gaps, compatibility and each requirement's verdict per model). Look at any run with `compare --run NAME` (add `--html` for a web page, `--blind` to hide model names).

Postings: `--url` (scraped, from your database), `--linkedin-url LINK` (live LinkedIn posting), `--posting-file FILE.json` (your own).
`--mode auto|bridge` needs each posting's gaps and compatibility. By default they are worked out once by `--ref-model` and shared by every model (`--compat frozen`); `--compat own` lets each model work out its own.

## Notes
- **Ollama:** scoring and writing use a local model, set by `OLLAMA_MODEL` in `config\settings.py`. The environment variable of the same name overrides it for one PowerShell window only.
- **Database:** `data\jobs_db.sqlite`. All state persists between runs. Jobs are stored once; each profile scores them separately.
- **Statuses:** `scored`, `scoring_failed`, `filtered` (title, company, years or applicants), `blocked` (clearance or citizenship; no description kept), `closed` (posting closed; no description kept) and `duplicate`. A saved job found closed later gets an `applications` row with status `closed` instead; its score and documents stay.
- **Licenses and certifications:** list them in `resume.json` (`licenses`, `certifications`). A job that requires one you don't list is flagged with `⚠ license`, never dropped.
- **Submits only when you ask:** by default `apply.py` fills forms and stops. Two things can click Submit: `--url <job> --submit` (one job, after you review it and answer `y`), and `--full-auto` with `SUBMIT_MODE` set to `"safe-sites"` or `"all-sites"` (no question asked). The default is `"dry-run"`, which never submits.
- **More detail:** see the [README](README.md) and the pages in `docs\`.