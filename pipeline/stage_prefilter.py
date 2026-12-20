"""Stage 2 of find.py: the title, company and pay rules, before any description is downloaded."""

from filtering.title_company import filter_reason
from filtering.hard_blockers import blocked_reason
from pipeline.rows import job_from_row, job_label, save_blocked, save_filtered, short_reason
from views import ui


def prefilter(todo):
    """Stage 2: title, company and pay rules. These need no description, so they run BEFORE any description is fetched and
    save those requests. Returns (the jobs kept, how many were rejected)."""
    ui.step("PRE-FILTER", "Title, company and pay rules, checked before any description is downloaded.")

    filtered_count, kept = 0, []
    for n, (idx, row) in enumerate(todo.iterrows(), start=1):
        job = job_from_row(row)
        ui.tag("FILTER", f"Checking {n}/{len(todo)}: {job_label(job)}")
        blocker = blocked_reason(job["title"], "")   # a clearance or citizenship stated in the title itself
        reason = blocker or filter_reason(job["title"], job["company"], salary=job.get("salary"))
        if reason:
            (save_blocked if blocker else save_filtered)(job, reason)
            filtered_count += 1
            ui.tag("FILTER", f"Removed: {short_reason(reason)}", "bad")
        else:
            kept.append(idx)
            ui.tag("FILTER", "Kept: title, company and pay rules passed", "ok")

    ui.show()

    if todo.empty:
        ui.say("result", "nothing to check: every job was already handled on an earlier run")
    else:
        ui.say("result", f"{filtered_count} rejected, {len(kept)} kept")
    return todo.loc[kept], filtered_count
