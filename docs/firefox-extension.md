[← README](../README.md)

# Fill the form you have open (the Firefox extension)

You open a job form in your own Firefox and press the extension's button. It fills the required questions with the same
rules, resume and saved answers as `apply.py`, drafts the long questions, attaches the job's
resume and cover letter, and draws an orange line around what is left for you.

**It never presses Next or Submit, never signs in, and never ticks a box or signs a statement for you.** Nothing happens until you press the button.

## Set it up

1. Start the helper from the project root, and leave its window open:

   ```powershell
   python -m tools.autofill --profile admin
   ```

   Without `--profile` it uses your default profile. It shows a key. Ctrl-C stops it.
2. In Firefox, open `about:debugging#/runtime/this-firefox`, press **Load Temporary Add-on**, and choose `firefox_extension\manifest.json`.
3. Press the extension's button (it may be behind the puzzle piece in the toolbar), paste the key and press **Save key**.

Firefox removes a temporary extension when it closes, so step 2 has to be done again after a restart. The key should still be
saved then; if it isn't, paste it again. To keep the extension, it has to be signed with a free Mozilla account.

## Filling a form

Press the button, then **Fill this form**. The popup lists what is for you to answer (press one to go to it) and what was filled.
On the next page of the form, press Fill again. What is already filled in is never changed.

| What | What happens |
|---|---|
| Text boxes, dropdowns, Yes / No and other choices | Filled when a rule or a saved answer covers the question. A dropdown is opened, and searched when it is long, so filling can take a few seconds |
| Your work history | Filled from `resume.json`. When the form asks for your jobs, its own "Add Work Experience" is pressed for each one |
| Optional questions | Left blank, as `ANSWER_OPTIONAL_FIELDS` says. A box without a normal label counts as required when the text before it has a `*` drawn by the site's styling. If the `*` is typed as ordinary text there, the box is still taken as optional: fill it yourself |
| Required long questions | Drafted by the local model from your resume, with a dashed blue line. **Read them before you submit** |
| Other required questions without an answer | Left for you. You can save your answer for next time (see below) |
| Resume and cover letter | The job's own are attached, or made first when it has none (see below) |
| Other files, such as a transcript | Attach them yourself |
| Boxes to tick, signatures and legal statements | Always left for you |

### Drafts

They are written one after the other, by the same rules as `apply.py`'s, and a claim your resume doesn't support is taken out. The popup
lists them. What you typed yourself is never replaced. For another draft, empty the box and press Fill again. With
`DRAFT_FREE_TEXT = False` nothing is drafted.

### Saving your answers

Answer an orange question in the form, then open the popup: under the question is **Save "..." for next time**. The answer goes to
`learned_answers.json`, where `apply.py` finds it too. Questions that only fit one form can't be saved: long answers (except
about relocating), pay, whether you worked there before, work history and your social security number.

A saved answer is used when the same question is asked again. Relocation questions, and yes/no questions about a city, state or
country, are never answered with your own location: save your answers to those.

### The job, and its documents

When the form asks for a resume or a cover letter and the job has none yet, the helper makes them. That takes the model a while: the
popup says what it is doing, and you can go on with the form or close the popup meanwhile. If you go to another page of the form
before they are ready, press Fill again there.

A job that isn't in your database is read from its posting, scored and saved like any other, but marked as one you send yourself, so
a run never applies to it as well. If the page doesn't say which job it is, the popup asks you for the title, the company and the
description. When you already have the same job from another site, that one is used.

After you submit, open the popup and press **I submitted this application**. That records it as applied and starts tracking it, so
it isn't offered again.

The helper looks for the job by the page's link. Until the job is in your database, questions about pay and about having worked
there before are left for you, because their answers depend on the posting and the company.

## Who can reach your details

The helper listens only on this computer, and refuses anything without the key and anything a website asks for. The extension gets only
the answers for the form you are filling. Firefox says the extension can read every website, because a form can be on any site and
inside another site's page. It reads one only when you press Fill.

The key is in `data\autofill_key.txt`. To get a new one, stop the helper, delete the file and start the helper again.

## If something is wrong

- **"The helper isn't running"**: start it, then open the popup again.
- **"The key doesn't match"**: paste the key from the helper's window.
- **"No documents: ..."**: the reason follows. Often Ollama isn't running. Press Fill again once it is.
- **It filled nothing on a form you can see**: every question may be optional, or already filled in.
- **After changing `config\` files**: restart the helper. `resume.json` and saved answers are read each time. Documents that were already made stay as they are.
- **After changing `applying\sites\form_scan_js.py`**: run `python -m autofill.fields_js` (also after changing how `dropdowns.py` or `job_blocks.py` recognize things), then press Reload on the `about:debugging` page.

Self-tests: `python -m tests.autofill`, and `python -m tests.firefox_extension` (in a hidden Firefox with an empty profile; stop the helper first).
