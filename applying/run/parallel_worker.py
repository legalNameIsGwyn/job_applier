"""One application window, started by parallel_launch.py: copies your browser profile, fills the form and waits for you."""

import json
import shutil
import sys
import time
import traceback
from pathlib import Path

import config.apply_settings as _cfg
from applying.browser import open_profile
from applying.one_job import apply_to_job
from applying.run.worker_status import write_status
from applying.terminal import print_report, show_banner, show_result, style_prompt
from config.settings import PROJECT_DIR
from console.lines import decision, job_head, note, step
from db.writes import record_application
from runtime.run_mode import set_parking

PARALLEL_PROFILE_DIR = Path(getattr(_cfg, "PARALLEL_PROFILE_DIR", PROJECT_DIR / "browser_profile_workers"))

# Things in a browser profile that are caches or locks: not needed, and they make copying slow or fail.
PROFILE_SKIP = shutil.ignore_patterns(
    "Cache", "Cache2", "cache2", "Code Cache", "GPUCache", "GrShaderCache", "ShaderCache", "Crashpad",
    "crashes", "minidumps", "Singleton*", "lock", ".parentlock", "parent.lock", "*.lock", "*.tmp")


def _set_title(title: str) -> None:
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleTitleW(title)
    except Exception:
        pass


def _copy_profile(src: Path, dst: Path) -> None:
    """A private copy of your saved browser profile (logins) for this window."""
    src, dst = Path(src), Path(dst)
    shutil.rmtree(dst, ignore_errors=True)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not src.is_dir():
        dst.mkdir(parents=True, exist_ok=True)
        return
    try:
        shutil.copytree(src, dst, ignore=PROFILE_SKIP, dirs_exist_ok=True)
    except shutil.Error as e:   # a few locked files: the rest is copied, which is what matters
        print(f"  (couldn't copy {len(e.args[0])} profile file(s); continuing)")


def worker_main(spec_path: str) -> int:
    set_parking(False)   # these windows are for you: ask instead of parking
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    job, link, ats = spec["job"], spec["link"], spec["ats"]
    status_file = Path(spec["status_file"])
    n, total = spec["n"], spec["total"]
    label = f"{job['title'][:45]} - {job['company'][:25]}"

    def status(state: str, text: str) -> None:
        write_status(status_file, state=state, text=text)

    _set_title(f"[{n}/{total}] {job['company'][:30]}")
    try:   # same header as the main window, so each window shows which profile it loaded
        from config.settings import MIN_SCORE
        show_banner(f"FULL-AUTO {n}/{total}", MIN_SCORE)
    except Exception as e:
        note(f"(could not show the header: {e})")
    step(None, f"APPLYING {n}/{total}", right=f"score {job['match_score']:g}")
    print()
    job_head(job["title"], job["company"], link)
    status("working", "starting a browser window")

    profile = PARALLEL_PROFILE_DIR / f"{spec['run']}_job{n}"
    result, failed = None, False
    try:
        from playwright.sync_api import sync_playwright

        attention = {"n": 0}

        def report(r) -> None:
            print_report(r)
            attention["n"] = len(r.attention)
            status("working", f"filled a page ({attention['n']} field(s) need you)" if attention["n"] else "filled a page")

        def ask(prompt: str = "") -> str:
            if "submit it yourself" in prompt:       # the final question: the form is waiting for you
                text = (f"ready: {attention['n']} field(s) need you, then submit" if attention["n"]
                        else "ready: review the form and press Submit")
                _set_title(f"[{n}/{total}] READY - {job['company'][:28]}")
            else:
                text = "waiting for your answer in its window"
                _set_title(f"[{n}/{total}] QUESTION - {job['company'][:26]}")
            status("waiting", text)
            try:
                return input(style_prompt(prompt))
            finally:
                status("working", "working")

        note("Copying your browser profile...")
        _copy_profile(_cfg.BROWSER_PROFILE_DIR, profile)
        status("working", "filling the form")
        with sync_playwright() as p:
            context = open_profile(p, profile)
            try:
                result = apply_to_job(context, job, link, ats, ask=ask, show_report=report)
            finally:
                context.close()

        record_application(job["job_url"], result, apply_url=link, ats=ats)
        if result == "applied":
            try:
                import db.tracking as tracking
                from documents.naming import job_folder
                tracking.log_applied(job["job_url"], ats=ats, folder=job_folder(job).name)
            except Exception as e:                   # tracking must never break applying
                note(f"(couldn't start tracking: {e})")
        status("done", {"applied": "applied (recorded)", "skipped": "skipped for good", "opened": "left open, not finished",
                        "closed": "posting is closed"}.get(result, result))
        print()
        show_result(result)
    except KeyboardInterrupt:
        status("error", "stopped with Ctrl-C (not recorded)")
        failed = True
    except Exception as e:
        status("error", f"failed: {type(e).__name__}: {e}")
        print()
        decision("bad", f"failed: {type(e).__name__}: {e}")
        traceback.print_exc()
        failed = True
    finally:
        shutil.rmtree(profile, ignore_errors=True)

    if failed:
        try:
            input("\nPress Enter to close this window: ")
        except (EOFError, KeyboardInterrupt):
            pass
        return 1
    note("Closing this window...")
    time.sleep(3)
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:    # python -m applying.run.parallel_launch <spec file> --profile NAME
        sys.exit("This is started by  python apply.py --parallel N ; it is not run by hand.")
    sys.exit(worker_main(sys.argv[1]))
