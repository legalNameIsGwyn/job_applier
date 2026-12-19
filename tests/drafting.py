"""Checks the drafts of long answers without the model: your note, "Try again", and what the self-check leaves over.
Run it:  python -m tests.drafting
"""

import applying.answers.draft as draft
from applying.answers.draft import draft_answer, verify_draft

RESUME = {"name": "Ana Reyes", "experience": [{"company": "Northwind", "role": "Clerk", "years": "2023 - 2024", "bullets": ["Kept records in Excel"]}]}
TEXT = "I keep records in Excel. I flew to the moon. I speak Tagalog."


def check(label: str, got, wanted) -> None:
    assert got == wanted, f"{label}: got {got!r}, wanted {wanted!r}"
    print(f"ok  {label}")


def main() -> None:
    says = lambda unsupported, corrected: lambda prompt, schema: {"unsupported": unsupported, "corrected": corrected}
    check("nothing wrong: the draft stays", verify_draft("Why?", TEXT, "facts", says([], "")), TEXT)
    check("corrected: that text is used", verify_draft("Why?", TEXT, "facts", says(["I flew to the moon"], "I keep records.")), "I keep records.")
    check("a claim but no corrected text: only that sentence goes", verify_draft("Why?", TEXT, "facts", says(["flew to the moon"], "")), "I keep records in Excel. I speak Tagalog.")
    check("a claim that isn't in the draft: not used", verify_draft("Why?", TEXT, "facts", says(["owns a boat"], "")), None)
    check("everything is wrong: not used", verify_draft("Why?", "I flew to the moon.", "facts", says(["I flew to the moon."], "")), None)

    check("a sentence that leans on a removed one goes too", verify_draft("Why?", "I am tidy. I flew to the moon. This trip suits the job. I like Excel.", "facts",
          says(["I flew to the moon"], "")), "I am tidy. I like Excel.")
    note = "Mention that I volunteered at a library in 2022"
    own = "I am tidy. I volunteered at a library in 2022. I flew to the moon."
    check("what your note says is not an invented claim", verify_draft("Why?", own, "facts", says(["I volunteered at a library in 2022"], "I am tidy."), note), own)
    check("the rest is still checked, and a correction can't drop your note",
          verify_draft("Why?", own, "facts", says(["volunteered at a library in 2022", "flew to the moon"], "I am tidy."), note), "I am tidy. I volunteered at a library in 2022.")
    check("a number that isn't in your note is invented", verify_draft("Why?", "I am tidy. I volunteered at a library for five years.", "facts",
          says(["I volunteered at a library for five years."], "I am tidy."), note), "I am tidy.")
    asked = []

    def model(prompt, schema):
        asked.append(prompt)
        return {"answer": TEXT} if "answer" in schema["properties"] else {"unsupported": [], "corrected": ""}
    draft.ask_json = model
    job = {"title": "Clerk", "company": "Acme", "description": "Records"}
    check("a draft with your note", draft_answer("Why?", RESUME, job, note="I speak Tagalog", before="Old words"), TEXT)
    check("the note reaches the writing and the check, the old draft only the writing",
          (["I speak Tagalog" in p for p in asked], ["Old words" in p for p in asked]), ([True, True], [True, False]))
    check("a one-line box gets a short answer", draft_answer("Why?", RESUME, job, max_words=8), "I keep records in Excel.")
    print("\nAll drafting checks passed.")


if __name__ == "__main__":
    main()
