"""How a posting is shown in the terminal."""

from console.lines import decision, job_head, say


def show_posting(posting) -> None:
    job_head(posting.title or "(no title found)", posting.company or "(no company found)", posting.job_url)
    say("site", posting.site)
    say("location", posting.location or "(none found)")
    if posting.salary:
        say("pay", posting.salary)
    if posting.applicants is not None:
        say("applicants", str(posting.applicants))
    if posting.apply_url:
        say("apply link", posting.apply_url)
    text = posting.description
    say("description", f"{len(text)} characters" + (f": {text[:160]!r}..." if text else ""))
    if posting.closed:
        decision("bad", "this posting says it is closed")
    for note in posting.notes:
        decision("warn", note)
