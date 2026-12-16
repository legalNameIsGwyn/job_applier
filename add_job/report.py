"""How a posting is shown in the terminal."""
from views import ui



def show_posting(posting) -> None:
    ui.job_head(posting.title or "(no title found)", posting.company or "(no company found)", posting.job_url)
    ui.say("site", posting.site)
    ui.say("location", posting.location or "(none found)")
    if posting.salary:
        ui.say("pay", posting.salary)
    if posting.applicants is not None:
        ui.say("applicants", str(posting.applicants))
    if posting.apply_url:
        ui.say("apply link", posting.apply_url)
    text = posting.description
    ui.say("description", f"{len(text)} characters" + (f": {text[:160]!r}..." if text else ""))
    if posting.closed:
        ui.decision("bad", "this posting says it is closed")
    for note in posting.notes:
        ui.decision("warn", note)
