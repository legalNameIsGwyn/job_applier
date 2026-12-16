"""Stage 2 of find.py: the title and company rules, before any description is downloaded."""

from console.lines import say, step, tag
from filtering.title_company import filter_reason
from filtering.hard_blockers import blocked_reason
from pipeline.rows import job_from_row, job_label, save_blocked, save_filtered, short_reason


def prefilter(todo):
    """Stage 2: title and company rules. These need no description, so they run BEFORE any description is fetched and
    save those requests. Returns (the jobs kept, how many were rejected)."""
    step("PRE-FILTER", "Title and company rules, checked before any description is downloaded.")

    filtered_count, kept = 0, []
    for n, (idx, row) in enumerate(todo.iterrows(), start=1):
        job = job_from_row(row)
        tag("FILTER", f"Checking {n}/{len(todo)}: {job_label(job)}")
        blocker = blocked_reason(job["title"], "")   # a clearance or citizenship stated in the title itself
        reason = blocker or filter_reason(job["title"], job["company"])
        if reason:
            (save_blocked if blocker else save_filtered)(job, reason)
            filtered_count += 1
            tag("FILTER", f"Removed: {short_reason(reason)}", "bad")
        else:
            kept.append(idx)
            tag("FILTER", "Kept: title and company rules passed", "ok")

    print()

    if todo.empty:
        say("result", "nothing to check: every job was already handled on an earlier run")
    else:
        say("result", f"{filtered_count} rejected, {len(kept)} kept")
    return todo.loc[kept], filtered_count
