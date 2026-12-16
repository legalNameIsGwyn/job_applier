"""The submit policy: which required checkboxes --full-auto ticks, and whether a filled job WOULD be submitted.

This module does two things, both only in a --full-auto run (apply.py acts on the verdict; see SUBMIT_MODE):

  1. Required checkboxes. AUTO_TICK_BOXES lists which kinds get ticked: "consent" (ONLY boxes clearly identified as
     privacy policy, terms of use/service, data processing/protection, or permission to be contacted), "attestation"
     (legal statements: "I certify", "signature", "under penalty of perjury"...) and "all" (both of those). A box
     that matches neither ("I am at least 18", "I am authorized to work") is "other": it is NEVER ticked, whatever
     the setting, so the job parks for you. [] ticks nothing. A box that is not ticked is left for you, as always.
  2. The dry-run verdict. SUBMIT_MODE = "off" | "dry-run" | "safe-sites" | "all-sites". After a job is filled, the verdict says whether it
     should be submitted and, if not, why: the score is below AUTO_SUBMIT_MIN_SCORE (None = the apply minimum score
     of the run). The verdict goes to the run log (SUBMIT), the job's fill_report.txt and a count at the end of the run.
     "dry-run": nothing is submitted, the job stays "filled" either way.
     "safe-sites" and "all-sites" (called "on" in the code): a job that passes is submitted (sites in AUTO_SUBMIT_SITES, which
     SUBMIT_MODE fills in unless you set it); one below the floor, or on another site, is recorded as "held".

A model-drafted answer parks the job (it needs you to read it) unless AUTO_SUBMIT_DRAFTED is True.
Attended runs are never changed by anything here.
"""

from dataclasses import dataclass, field

import config.apply_settings as _cfg
from applying.links.ats_detect import site_key
from applying.submit.checkbox_rules import tick_boxes
from applying.submit.warn_once import warn_once
from runtime import run_log
from runtime.run_mode import full_auto
from views import ui

SUBMIT_MODES = {"off": "off", "dry-run": "dry-run", "safe-sites": "on", "all-sites": "on"}   # SUBMIT_MODE -> what the run does with a filled job
_floor: float | None = None            # the apply minimum score of this run (set by applying.run_pass.run)


def submit_mode() -> str:
    """SUBMIT_MODE as "off", "dry-run" or "on" ("safe-sites" and "all-sites" both mean "on"; AUTO_SUBMIT_SITES says
    which sites). A value that is none of those counts as "off" (and is said once)."""
    value = getattr(_cfg, "SUBMIT_MODE", "dry-run")
    mode = SUBMIT_MODES.get(str(value).strip().lower()) if value is not None else None
    if mode is None:
        warn_once("mode", f'SUBMIT_MODE = {value!r} is not "off", "dry-run", "safe-sites" or "all-sites": treating it as "off".')
        return "off"
    return mode


def submit_sites() -> set[str]:
    """AUTO_SUBMIT_SITES as a set of switch names ("greenhouse", "lever", "ashby", "workday", "generic")."""
    raw = getattr(_cfg, "AUTO_SUBMIT_SITES", ["greenhouse", "lever", "ashby"])
    if raw is None:
        raw = []
    if isinstance(raw, str):
        raw = [raw]
    return {str(name).strip().lower() for name in raw}


def site_allowed(ats: str | None) -> bool:
    return site_key(ats) in submit_sites()


def drafted_ok() -> bool:
    """--full-auto only: model-drafted answers do not park the job (AUTO_SUBMIT_DRAFTED = True)."""
    return full_auto() and bool(getattr(_cfg, "AUTO_SUBMIT_DRAFTED", False))


def set_floor(min_score: float | None) -> None:
    """applying.run_pass.run tells the policy this run's minimum score; AUTO_SUBMIT_MIN_SCORE = None follows it."""
    global _floor
    _floor = min_score


def submit_floor() -> float:
    value = getattr(_cfg, "AUTO_SUBMIT_MIN_SCORE", None)
    if value is not None:
        return float(value)
    return float(_floor) if _floor is not None else 0.0


@dataclass
class Verdict:
    mode: str
    submit: bool
    reasons: list = field(default_factory=list)
    score: float = 0.0
    floor: float = 0.0
    drafted: int = 0
    ticked: int = 0

    def line(self) -> str:
        if self.mode == "on":
            return "submitting" if self.submit else "held: " + "; ".join(self.reasons)
        what = "would submit" if self.submit else "would hold: " + "; ".join(self.reasons)
        return f"{what} ({self.mode}; nothing is submitted)"


_tally = {"would_submit": 0, "held": 0, "applied": 0, "unverified": 0}
_held_reasons: dict[str, int] = {}


def reset_tally() -> None:
    _tally.update(would_submit=0, held=0, applied=0, unverified=0)
    _held_reasons.clear()


def judge(job: dict, pages: list, ats: str | None = None) -> Verdict | None:
    """The verdict for a job that was just filled, or None (attended run, or SUBMIT_MODE = "off")."""
    mode = submit_mode()
    if mode == "off" or not full_auto():
        return None
    score = float(job.get("match_score") or 0)
    floor = submit_floor()
    reasons = []
    if score < floor:
        reasons.append(f"score {score:g} is below the submit floor {floor:g}")
    if ats is not None and not site_allowed(ats):
        reasons.append(f"{ats} is not in AUTO_SUBMIT_SITES")
    filled = [item for report in pages for item in report.filled]
    verdict = Verdict(mode=mode, submit=not reasons, reasons=reasons, score=score, floor=floor,
                      drafted=sum(1 for _l, _v, src in filled if src == "draft"),
                      ticked=sum(1 for _l, _v, src in filled if src == "ticked"))
    _tally["would_submit" if verdict.submit else "held"] += 1
    for reason in reasons:
        key = "score below the floor" if reason.startswith("score") else "site not in AUTO_SUBMIT_SITES" if "AUTO_SUBMIT_SITES" in reason else reason
        _held_reasons[key] = _held_reasons.get(key, 0) + 1
    run_log.log("SUBMIT", "verdict", job=job.get("job_url"), mode=mode, would_submit=verdict.submit, score=score,
               floor=floor, drafted_answers=verdict.drafted, ticked_boxes=verdict.ticked, reasons="; ".join(reasons) or None)
    return verdict


def count_submitted(status: str) -> None:
    """apply.py tells the policy how a Submit click ended ("applied" or "submitted-unverified"), for the run summary."""
    _tally["applied" if status == "applied" else "unverified"] += 1


def show_summary() -> None:
    """End of a run: how many filled jobs would have been submitted. Silent when there were no verdicts."""
    total = _tally["would_submit"] + _tally["held"]
    if not total:
        return
    held = ", ".join(f"{n} x {why}" for why, n in sorted(_held_reasons.items()))
    if submit_mode() == "on":
        sent = _tally["applied"] + _tally["unverified"]
        ui.tag("SUBMIT", f"on: of {total} filled job(s), {_tally['applied']} submitted and confirmed, {_tally['unverified']} submitted "
               f"but unconfirmed (check them), {_tally['held']} held" + (f" ({held})" if held else "")
               + f", {_tally['would_submit'] - sent} not submitted (parked after the click, stopped, or an unsupported site).",
               "warn" if _tally["unverified"] else None)
    else:
        ui.tag("SUBMIT", f"{submit_mode()}: of {total} filled job(s), {_tally['would_submit']} would be submitted and "
               f"{_tally['held']} held" + (f" ({held})." if held else ".") + " Nothing was submitted.")
    run_log.log("SUBMIT", "summary", mode=submit_mode(), filled=total, would_submit=_tally["would_submit"],
               held=_tally["held"], submitted=_tally["applied"], unverified=_tally["unverified"], held_because=held or None)


def describe() -> str:
    """One line for  python -m tools.control status."""
    boxes = ", ".join(sorted(tick_boxes())) or "none"
    floor = getattr(_cfg, "AUTO_SUBMIT_MIN_SCORE", None)
    return (f'SUBMIT_MODE = "{getattr(_cfg, "SUBMIT_MODE", "dry-run")}" ({"jobs that pass are SUBMITTED" if submit_mode() == "on" else "nothing is submitted"}); score floor '
            f'{floor if floor is not None else "= the apply minimum score"}; '
            f'--full-auto ticks required boxes: {boxes}; submits {', '.join(sorted(submit_sites())) or 'no site'}; drafted answers {"allowed" if getattr(_cfg, "AUTO_SUBMIT_DRAFTED", False) else "park the job"}')
