[← README](../README.md)

# Reference

## Project layout

```
hanapply\
  find.py  apply.py   the two main commands
  README.md  CMDLIST.md  requirements.txt  .gitignore
  docs\               how-it-works, applying, discord-bot, firefox-extension, settings, reference

  config\             settings, apply_settings, answers, filter_rules, keywords, job_notes, prompts, writing_style,
                      theme, presets, profile_loader (picks and applies the active profile)
  profiles\           one folder per profile (profile.py, resume.json, applications\, applications.xlsx); _generic is the template

  pipeline\           find.py's steps: run, stage_scrape, stage_prefilter, stage_descriptions, stage_scoring, stage_results,
                      stage_documents, stage_recheck; also rescore, summary, rows
  scraping\           search (LinkedIn, Indeed), linkedin_page, descriptions
  filtering\          title_company, years_of_experience, applicant_limit, hard_blockers
  scoring\            score_one_job, model_score, keyword_score, calibration, compat_model, compat_math, compat_labels, resume_loader
  jobinfo\            duplicates, eligibility, salary, notes, summary, job_label
  still_open\         check_url, recheck_new, recheck_saved, indeed_browser, indeed_policy, closed_text, manual_prompts
  documents\          create, documents_for_job, tailor_resume, cover_letter, bridges, modes, docx_builders, naming, notes_file, style_checks
  sheet\              file_io, job_rows, db_sync, auto_sync, status_rules, status_lookup, conflict_prompts, sync_report

  applying\           run_pass (one pass over the jobs), one_job, parked, park_reasons, question_pictures, browser, report, terminal
    sites\            standard_form (Greenhouse, Lever, Ashby), workday, generic_site, find_form, form_scan_js, dropdowns,
                      phone_box, redrawn_form, popups, popup_list, carry_on, steps
    answers\          engine, matching, place, school, education, learned, draft, review, ask_you,
                      about_job (pay, onsite, worked here before)
    links\            ats_detect, employer_links, company_boards, linkedin_lookup, linkedin_page, linkedin_batch, link_markers
    submit\           policy, checkbox_rules, warn_once, submit_flow, find_button, click, page_evidence, classify_outcome
    run\              scheduler (the --full-auto loop), loop_state, parallel_launch, parallel_worker, worker_status, notify
  add_job\            identify_link, steps, adapters, report, types; sites\ (linkedin, indeed)

  remote\             the Discord bot: discord_app, messages, program (starting and stopping runs),
                      inbox (questions and answers), settings (token and IDs),
                      send_one (fills one job and submits it once you approve), button_pictures, documents, draft_one,
                      window (its own terminal), indeed_jobs and indeed_desk (/indeed)

  autofill\           the helper for the Firefox extension: server, routes (what it can be asked), plan (what goes in each field),
                      find_job, posting, new_job, documents, drafts, tasks (work that takes a while), fields_js
  firefox_extension\  the extension: background, popup, fill (runs in the page), fields (written by autofill.fields_js)

  tools\              one file per command: autofill, draft, profile, settings, rating, show_jobs, summary, rescore, recheck_jobs, stats, track,
                      addjob, popups, control, discord_bot, sheet_sync, reset_data, doctor
    diagnostics\      check_linkedin_page
    legacy\           migrate_old_db
  profile_tools\      the code behind tools.profile
  settings_tools\     the code behind tools.settings
  rating\             the code behind tools.rating

  db\                 models, engine, schema_patch, writes, the *_queries files, ratings, calibrations, tracking, open_checks,
                      active_profile, profile_cli
  llm\                ollama_client, prompt_template
  runtime\            run_lock, last_run, control_file, run_log, run_mode, daily_limits, pacing, stop_flag, soft_ctrl_c, ask, dates,
                      exit_codes, process_info
  console\            colors, layout, lines, job_card, prompts, library_logs, demo
  views\              ui (the one place that will decide how things are shown and asked)

  devtools\model_test\   compares how different models score and write
  tests\              form_filling, popups, carry_on, sheet_sync, submit_outcome, job_answers,
                      parked_questions, discord_bot, remote_send, indeed_helper,
                      remote_window, missed_questions, drafting, draft, question_pictures, autofill, firefox_extension, freehire_links, cover_letter, recheck_saved (run one with python -m tests.form_filling)

  data\               jobs_db.sqlite, backups\, logs\, reports\, archived_applications\, learned_answers.json, control.txt...
  browser_profile\    the browser's saved logins (name depends on BROWSER_PROFILE_DIR)
```

Only `find.py` and `apply.py` run as scripts. Everything else runs as a module from the project root, for example
`python -m tools.show_jobs`.

### `resume.json`

```
name, contact contact {email, phone, location, address, zip, county, linkedin, github}, work_authorization, availability,
self_identification {gender, race_ethnicity, veteran_status, disability_status, nationality, sexual_orientation, transgender},
summary,
skills [...], certifications [{name, date, credential_id | url}], education [{degree, school, years}],
experience [{role, company, years, bullets [...], description, reason_for_leaving}],
projects [{name, url, bullets [...], description, skills [...]}],
licenses [{name, state, expires}]
```

`licenses` (for example a driver's license) is optional but recommended: only `name` is required, and `[]` means you hold none. A job that requires a license or certification you don't list is flagged, never dropped.

Optional: `legal_name` (used for "legal name" fields); `interests` and `transferable_experience` (lists of short
phrases; bridge lines may use them, and anything written there is treated as a true fact about you). Use a location
like `Norfolk, VA` (city, then state): a form's state field is filled from the second part. Only list things that are
true; documents and form answers are built only from this file.

`contact.county` ("Orange") and `reason_for_leaving` of a job are optional (some forms want one for the job you have now too). They only answer form questions about them; without
them, such a question is left for you.

`contact.linkedin` and `self_identification` are optional. `self_identification` is private: it only answers
voluntary self-identification questions on forms and is never put in a resume or cover letter. Write each value close
to the form's wording (for example "Asian" or "I am not a protected veteran"); empty means "decline to answer".

### Database (`data\jobs_db.sqlite`, SQLAlchemy over SQLite)

| Table | Holds |
|---|---|
| `profiles` | one row per profile |
| `jobs` | the scraped posting, stored once (`job_url` is unique), with `apply_url`, `salary`, `is_duplicate`, `last_checked` (when the posting was last confirmed open or closed) |
| `job_scores` | one row per job and profile: status (`scored`, `scoring_failed`, `filtered`, `blocked`, `closed`, `duplicate`), final `match_score` (`-1` = failed, `0` = rejected), `model_score`, `keyword_score`, `compat_pct`, `compat_detail_pct`, `compat_missing`, `compat_capped`, `matched_skills`, `gaps` |
| `ratings`, `calibrations` | your hand ratings and every fit of the score blend, per profile |
| `applications` | one row per job you opened to apply: `applied`, `skipped`, `opened`, `filled`, `closed` or `parked` (with the reason and the questions that need you) |
| `tracking`, `tracking_events` | application stage, contact, dates and notes, and the history behind `tools.stats` |

Older databases are upgraded automatically (new columns are added on start). `python -m tools.legacy.migrate_old_db` copies a database
from the old single-table layout into this one without changing the old file.

## Not built yet

- "Why low" reasons under low-scoring jobs (for example "requires PhD", "requires secret clearance")
- Several parents for a profile (`EXTENDS = ["a", "b"]`); the `--profile` lookup still reads `sys.argv` instead of a
  settings lookup
- `tools.profile check` doesn't validate the compatibility, bridge and boilerplate prompts; the generic profile template
  doesn't list `COMPAT_DETAIL`, `HARD_REQ_CAP`, `TAILOR_MODE`, `MAX_BRIDGE_LINES` or the applications list settings (`CSV_LOG`, `CSV_FORMAT`)
- Showing only the detailed compatibility percentage (the rough one is still shown beside it); a command that fills
  compatibility for old jobs without re-scoring them; an ignore list for vague requirements such as "gain hands-on
  technical expertise"
- A cover-letter warning for "-ing" significance phrases
- Filling LinkedIn Easy Apply and Indeed's own forms; finding the employer link for Indeed jobs
- Showing the applicant count in `tools.show_jobs` and `tools.summary` (it isn't stored in the database)
- Reading the company's website (mission, values, what it does) for `tools.draft` and the cover letters
- Tracking by email (outcomes are entered by hand with `tools.track`, or in the applications list)
- PDF export (documents are `.docx`)
- Scheduled runs (Windows Task Scheduler can run `python find.py` for you)
- Automated tests (the fillers were checked on mock pages only)
