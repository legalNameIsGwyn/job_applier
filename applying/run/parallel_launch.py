"""Apply to several jobs at once: one terminal window and one browser window per job.

This terminal (where you ran  python apply.py) only shows a short summary. Each job gets its own
window with the full details. In that window the tool fills the form, and then waits for you:

  - "ready: review the form and press Submit"   nothing needed you; check the browser window and submit it
  - "ready: N field(s) need you, then submit"   fill in what is listed under NEEDS YOUR ATTENTION, then submit
  - "waiting for your answer"                   the tool asked a question in that window; type the answer

When you have submitted (or decided not to), answer the last question in that window:
a = I submitted it,  s = skip this job for good,  Enter = not yet,  r = keep filling from this page. The window then closes by itself.
These windows never click Submit: you do.

How it works: the main program writes the documents (one at a time, because the local model does the
writing), then starts at most PARALLEL_JOBS windows. Each runs  python -m applying.run.parallel_worker <job file>  with
its own copy of your saved browser profile, because one profile can't be open in two browsers at once.
When a window finishes, the next job starts. Copies are deleted afterwards, so a site account you create
inside one of these windows (a Workday account, for example) is not kept: create it once with
python apply.py --url <job> --parallel 1  which uses your real profile.
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from config.settings import PROJECT_DIR
from applying.run.worker_status import read_status, write_status
from db.active_profile import active_profile_name
from views import ui

RUNS_DIR = PROJECT_DIR / "data" / "apply_runs"


def _spawn(spec: Path):
    """Start one worker in a NEW console window (Windows)."""
    # --profile: the new window must load the same profile as this one
    return subprocess.Popen([sys.executable, "-m", "applying.run.parallel_worker", str(spec), "--profile", active_profile_name()],
                            cwd=str(PROJECT_DIR), creationflags=subprocess.CREATE_NEW_CONSOLE)


def launch_all(ready: list, parallel: int, prepare=None, poll: float = 2.0, spawn=None) -> list[dict]:
    """Open every (job, link, ats) in ready, `parallel` at a time, and show a summary here.

    prepare(job) is called first for each job, one after another (it makes the resume and cover letter).
    Returns one dict per job with its final state.
    """
    spawn = spawn or _spawn
    if spawn is _spawn and os.name != "nt":
        ui.tag("APPLY", "Separate terminal windows are only set up for Windows. Use  --parallel 1  here.")
        return []
    run_dir = RUNS_DIR / datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    total = len(ready)
    parallel = max(1, min(parallel, total))
    ui.tag("APPLY", f"{total} application(s), {parallel} window(s) at a time. Details are in each window; "
             f"this one shows progress.\n")

    queue = []
    for n, (job, link, ats) in enumerate(ready, start=1):
        label = f"{job['title'][:38]} - {job['company'][:22]}"
        if prepare:
            ui.tag("APPLY", f"Documents {n}/{total}: {label}")
            try:
                prepare(job)
            except Exception as e:
                ui.tag("APPLY", f"Couldn't make the documents ({type(e).__name__}: {e}). Skipping this job.", "bad")
                continue
        spec, status = run_dir / f"job{n}.json", run_dir / f"job{n}.status.json"
        spec.write_text(json.dumps({"job": job, "link": link, "ats": ats, "n": n, "total": total,
                                    "status_file": str(status), "run": run_dir.name}), encoding="utf-8")
        write_status(status, state="queued", text="waiting for a free window")
        queue.append({"n": n, "label": label, "spec": spec, "status": status})

    running, shown, results = {}, {}, []
    try:
        while queue or running:
            while queue and len(running) < parallel:
                item = queue.pop(0)
                running[item["n"]] = (spawn(item["spec"]), item)
                ui.tag("APPLY", f"Opened window {item['n']}/{total}: {item['label']}")
            for n, (proc, item) in list(running.items()):
                st = read_status(item["status"])
                text = st.get("text", "")
                if text and shown.get(n) != text:
                    ui.say(f"[{n}/{total}]", f"{item['label']}: {text}")
                    shown[n] = text
                if proc.poll() is not None:
                    del running[n]
                    st = read_status(item["status"])
                    if st.get("state") not in ("done", "error"):
                        ui.say(f"[{n}/{total}]", f"{item['label']}: window closed before finishing (not recorded)", "yellow")
                        st = {"state": "closed", "text": "window closed before finishing"}
                    results.append({"n": n, "label": item["label"], **st})
            time.sleep(poll)
    except KeyboardInterrupt:
        ui.show()
        ui.tag("APPLY", "Stopped watching. Windows that are already open keep running on their own.")
        return results

    ui.show()

    ui.tag("APPLY", f"Finished {len(results)} application(s):")
    for r in sorted(results, key=lambda r: r["n"]):
        ui.say(f"{r['n']}.", f"{r['label']}: {r.get('text', r.get('state'))}",
               {"done": "green", "error": "red", "closed": "yellow"}.get(r.get("state")))
    return results
