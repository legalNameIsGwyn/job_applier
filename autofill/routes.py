"""What the extension can ask the helper. Each function takes the request (a dict) and returns the reply."""

from applying.answers.learned import remember
from applying.links.ats_detect import detect_ats
from autofill.documents import documents
from autofill.drafts import draft
from autofill.find_job import find_job, link_keys
from autofill.new_job import save_new
from autofill.plan import make_plan
from autofill.posting import read_posting
from autofill.tasks import Tasks
from config.profile_loader import read_resume
from config.apply_settings import LEARNED_ANSWERS_FILE
from config.settings import RESUME_FILE
from db.apply_queries import get_candidates
from db.job_queries import job_state
from db.tracking import log_applied
from db.writes import record_application
from documents.naming import job_folder
from runtime import run_log
from views import ui


class Routes:
    def __init__(self):
        self.tasks = Tasks()
        self.known: dict[tuple, str] = {}   # pages whose job was worked out while the helper runs: link key -> job_url
        self.offered: set[str] = set()       # questions whose answer may be saved
        self.all = {"/answers": self.answers, "/prepare": self.prepare, "/draft": self.draft, "/task": self.task,
                    "/save": self.save, "/applied": self.applied}

    # ---- which job
    @staticmethod
    def _links(asked: dict) -> list[str]:
        return [u for u in (asked.get("url"), asked.get("frame_url")) if isinstance(u, str)]

    def _keys(self, asked: dict) -> set[tuple]:
        return set().union(*(link_keys(u) for u in self._links(asked)))

    def _job(self, asked: dict) -> dict | None:
        url = next((self.known[k] for k in self._keys(asked) if k in self.known), None)
        if url:
            return next(iter(get_candidates(0, 0, set, url=url)), None)
        return find_job(self._links(asked))

    @staticmethod
    def _about(job: dict | None) -> dict | None:
        if not job:
            return None
        state = job_state(job["job_url"]) or {}
        return dict(title=job["title"], company=job["company"], status=state.get("application_status") or state.get("sheet_status"))

    # ---- the requests
    def answers(self, asked: dict) -> dict:
        """The page's links and fields in, what to fill out (autofill/plan.py)."""
        job = self._job(asked)
        plan = make_plan(asked.get("fields"), job, read_resume(RESUME_FILE), add_job=asked.get("add_job"))   # read each time, so an edit counts at once
        if not asked.get("again"):   # one press asks again for questions that appear after an answer
            ui.tag("AUTOFILL", f"{job['title']} at {job['company']}" if job else "A job that isn't in your database")
        for f in plan["fill"]:
            ui.note(f"  {f['label'][:80]}: {f['shown']}  ({f['source']})")
        self.offered.update(f["save_as"] for f in plan["needs"] if f["save_as"])
        run_log.log("AUTOFILL", "form answered", job=job["job_url"] if job else None, fill=len(plan["fill"]), needs=len(plan["needs"]))
        return dict(plan, job=self._about(job))

    def prepare(self, asked: dict) -> dict:
        """Start on the job's documents. {"task"}, or {"missing": what was found} when you have to say which job it is."""
        job, posting = self._job(asked), None
        if not job:
            posting, enough = read_posting(asked.get("posting"))
            if not enough:
                return dict(missing=posting)
        keys, page = self._keys(asked), str(asked.get("url") or "")

        def work(say) -> dict:
            url = job["job_url"] if job else save_new(page, posting, say)
            self.known.update({k: url for k in keys})
            return dict(files=documents(url, say))
        return dict(task=self.tasks.add(job["job_url"] if job else page, work))

    def draft(self, asked: dict) -> dict:
        """Start on the answer to one long question: {"task"}."""
        job, question, longest = self._job(asked), str(asked.get("question") or "").strip()[:2000], asked.get("max")
        if not job or not question:
            raise ValueError("a draft needs a job from your database and a question")
        return dict(task=self.tasks.add(f"{job['job_url']} {question}", lambda say: draft(question, job, longest if isinstance(longest, int) else None, say)))

    def save(self, asked: dict) -> dict:
        """Remember your own answer for the next form, where apply.py finds it too."""
        name, value = asked.get("save_as"), str(asked.get("value") or "").strip()
        if name not in self.offered or not value:
            raise ValueError("this answer can't be saved")
        remember(LEARNED_ANSWERS_FILE, name, value)
        ui.tag("AUTOFILL", f"Saved your answer to: {name[:100]}", "ok")
        return dict(saved=True)

    def task(self, asked: dict) -> dict:
        return self.tasks.about(str(asked.get("task")))

    def applied(self, asked: dict) -> dict:
        """You submitted the form yourself."""
        job = self._job(asked)
        if not job:
            raise ValueError("this job isn't in your database")
        url, ats = job["job_url"], detect_ats(asked.get("url"))
        record_application(url, "applied", ats=ats, note="you said so in Firefox")
        folder = job_folder(job)
        log_applied(url, ats=ats, folder=folder.name if folder.exists() else None)
        ui.tag("AUTOFILL", f"Applied: {job['title']} at {job['company']}", "ok")
        return dict(job=self._about(job))
