"""The steps `python -m tools.addjob` runs for one job link, in order.

    check_link -> find_saved_job -> read_posting -> score_posting -> save_score -> check_filters -> make_documents
    -> hand_to_apply

Each step is a small function  step(run, svc)  that reads and fills in the Run, and raises Stop to end the command (with a
message and an exit code). `svc` does everything that touches the outside world (the web, the database, the model,
the terminal, apply.py); add_job/adapters.py is the real one, tests pass a fake. To add a feature, write one more step
and put it in STAGES: nothing else has to change.

Exit codes: 0 done, 2 the link or posting couldn't be used, 3 stopped on purpose (you said no, already applied...),
4 set aside on the parked list (--mode auto), or whatever apply.py exited with.
"""

from dataclasses import dataclass, field

from add_job.types import IntakeError, Posting
from views import ui

# An application in one of these states means you are done with the job: stop unless --again.
DONE_STATUSES = ("applied", "submitting", "submitted-unverified", "screening", "interview", "offer",
                 "rejected", "ghosted", "withdrawn", "closed")


class Stop(Exception):
    def __init__(self, message: str, code: int = 3, kind: str = "warn"):
        super().__init__(message)
        self.message, self.code, self.kind = message, code, kind


@dataclass
class Run:
    raw: str                               # the link as typed
    mode: str = "semi"                     # "semi" (you answer and confirm Submit) or "auto" (follows SUBMIT_MODE)
    no_apply: bool = False                 # stop after the documents
    again: bool = False                    # carry on even if you already applied
    ignore_filters: bool = False           # carry on past filter hits without asking
    profile: str | None = None
    source: object = None                  # the add_job/sites module for the site
    url: str = ""                          # the clean job link
    posting: Posting | None = None         # what was read from the page (None when the job was already saved)
    job: dict | None = None                # the job as the pipeline uses it
    state: dict | None = None              # the saved job, if there is one (db.job_queries.job_state)
    reused: bool = False                   # True when the saved score is used instead of scoring again
    score_posting: dict | None = None
    model: float | None = None
    keyword: float | None = None
    compat: dict | None = None
    final: float | None = None             # the final score
    reasons: list = field(default_factory=list)


def check_link(run: Run, svc) -> None:
    run.source, run.url = svc.identify(run.raw)
    ui.tag("ADDJOB", f"{run.source.NAME}: {run.url}", "ok")


def find_saved_job(run: Run, svc) -> None:
    run.state = svc.state(run.url)
    if not run.state:
        return
    status = run.state.get("application_status") or run.state.get("sheet_status")
    if status in DONE_STATUSES and not run.again:
        raise Stop(f"You already have this job as '{status}'. Add --again to go on anyway.")
    if status:
        ui.decision("warn", f"this job is already in your list as '{status}'")
    if run.state.get("score_status") == "scored" and (run.state.get("description") or "").strip():
        run.reused, run.job, run.final = True, run.state, run.state["match_score"]
        ui.tag("ADDJOB", f"Already in your database with score {run.final:g}: using it (no reading or scoring again).", "ok")


def read_posting(run: Run, svc) -> None:
    if run.reused:
        return
    ui.tag("ADDJOB", "Reading the posting...")
    run.posting = svc.read(run.source, run.url)
    svc.show(run.posting)
    run.job = run.posting.as_job()
    if run.posting.closed:
        svc.save_closed(run.job)
        raise Stop("This posting is closed, so there is nothing to apply to. (Saved as closed.)", 3, "bad")
    if not run.posting.description.strip():
        raise Stop("The page had no job description, so it can't be scored. Try again in a minute, or paste the "
                   "description into the database yourself.", 2, "bad")


def score_posting(run: Run, svc) -> None:
    if run.reused:
        return
    ui.tag("ADDJOB", "Scoring...")
    try:
        run.score, run.model, run.keyword, run.compat = svc.score(run.job)
    except Exception as e:
        raise Stop(f"Scoring failed ({e}). Is Ollama running and is the model pulled?", 2, "bad") from None
    run.final = run.score["match_score"]
    ui.decision("ok", f"suitability {run.final:g}/10 · compatibility {svc.compat_text(run.compat)}")


def save_score(run: Run, svc) -> None:
    if run.reused:
        return
    svc.save(run.job, run.score, run.model, run.keyword, run.compat)
    run.state = svc.state(run.url)


def check_filters(run: Run, svc) -> None:
    """Your filters and minimum score, applied to a job you chose yourself: show what would have skipped it, then ask."""
    reasons = svc.filter_reasons(run.job, run.posting)
    late = svc.late_reason(run.compat) if run.compat else None
    if late:
        reasons.append(late)
    if run.final is not None and run.final < svc.min_score():
        reasons.append(f"score {run.final:g} is below your minimum of {svc.min_score():g}")
    twin = svc.duplicate_of(run.job)
    if twin:
        reasons.append(f"looks like the same job as '{twin['title']}' at {twin['company']} ({twin.get('job_url', '')})")
    run.reasons = reasons
    if not reasons:
        ui.decision("ok", "no filter would skip this job")
        return
    for reason in reasons:
        ui.decision("warn", f"would normally be skipped: {reason}")
    if run.ignore_filters:
        return
    if run.mode == "auto":
        svc.park(run.url, "held by a filter", "; ".join(reasons))
        raise Stop("Set aside on the parked list because of the filter hit(s) above. To go on with it yourself: "
                   f"python apply.py --parked --url {run.url}", 4)
    if not svc.confirm("Continue anyway? (y/n): "):
        svc.skip(run.url, "; ".join(reasons))
        raise Stop("Okay, skipped. It stays in your database marked 'skipped'.", 3)


def make_documents(run: Run, svc) -> None:
    try:
        name, made = svc.docs(run.state or run.job)
    except Exception as e:   # applying makes them on demand, so this isn't the end
        ui.decision("warn", f"documents not made ({e}); apply.py will try again")
        return
    ui.decision("ok", f"{'created' if made else 'already there'}: {name}")


def hand_to_apply(run: Run, svc) -> None:
    flag = "--submit" if run.mode == "semi" else "--full-auto"
    if run.no_apply:
        ui.tag("ADDJOB", f"Stopped before applying (--no-apply). To apply later: python apply.py --url {run.url} {flag}"
               + (f" --profile {run.profile}" if run.profile else ""), "ok")
        return
    ui.tag("ADDJOB", f"Handing over to apply.py ({run.mode}).")
    code = svc.handoff(run.url, run.mode, run.profile)
    if code:
        raise Stop(f"apply.py ended with code {code}.", code, "bad")


STAGES = [check_link, find_saved_job, read_posting, score_posting, save_score, check_filters, make_documents, hand_to_apply]


def read_only(run: Run, svc) -> None:
    """--read-only: show what the page says and stop. Saves nothing."""
    ui.tag("ADDJOB", "Reading the posting...")
    posting = svc.read(run.source, run.url)
    svc.show(posting)


READ_ONLY_STAGES = [check_link, read_only]


def run_stages(run: Run, svc, stages=None) -> int:
    for stage in stages or STAGES:
        try:
            stage(run, svc)
        except Stop as s:
            ui.tag("ADDJOB", s.message, s.kind)
            return s.code
        except IntakeError as e:
            ui.tag("ADDJOB", str(e), "bad")
            return 2
        except KeyboardInterrupt:
            ui.tag("ADDJOB", "Stopped (Ctrl-C).", "warn")
            return 130
    return 0
