"""Pictures of what a parked job needs from you, for the Discord bot: the part of the form around each question, and the page
a job got stuck on.

They are kept in data/question_pictures/JOB/ until the job is parked again or leaves the parked list. A picture that can't be
taken is left out: it must never stop a form.
"""

import hashlib
import io
import shutil
import time
from pathlib import Path

from applying.answers.matching import question_key
from applying.sites.redrawn_form import scan
from config.settings import PROJECT_DIR
from runtime import run_log
from runtime.run_mode import parking_enabled

FOLDER = PROJECT_DIR / "data" / "question_pictures"
PAGE = "page.jpg"
MOST = 12                  # per page of a form
AROUND = 170               # how much of the page to show above and below a question
TALLEST = 900
NARROWEST = 760            # a picture is cut to the part around the question, so you can read it on a phone
RED = (214, 32, 32)
# The question's box on the page. Some sites hide the real one and draw their own: then what is drawn around it.
VISIBLE_JS = """e => { for (let p = e, i = 0; p && i < 6; p = p.parentElement, i++) {
  const r = p.getBoundingClientRect(); if (r.width > 8 && r.height > 8) return p; } return e; }"""


def _name(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def folder_for(job_url: str) -> Path:
    return FOLDER / _name(job_url)


def picture_of(job_url: str, key: str) -> Path | None:
    """The picture of one question (key = question_key of its label), if there is one."""
    path = folder_for(job_url) / f"q_{_name(key)}.jpg"
    return path if path.exists() else None


def page_picture(job_url: str) -> Path | None:
    path = folder_for(job_url) / PAGE
    return path if path.exists() else None


def forget(job_url: str, before: float | None = None) -> None:
    """Throw this job's pictures away. before: only those of an earlier try."""
    folder = folder_for(job_url)
    if before is None:
        return shutil.rmtree(folder, ignore_errors=True)
    for path in folder.glob("*.jpg"):
        try:
            if path.stat().st_mtime < before - 2:
                path.unlink()
        except OSError:
            pass


def _picture(page, elements: list, path: Path) -> None:
    from PIL import Image, ImageDraw
    shown = [e.evaluate_handle(VISIBLE_JS).as_element() for e in elements]
    shown[0].evaluate("e => e.scrollIntoView({block: 'center', behavior: 'instant'})")
    page.wait_for_timeout(120)
    boxes = [b for b in (e.bounding_box() for e in shown) if b]
    left, top = min(b["x"] for b in boxes), min(b["y"] for b in boxes)
    right, bottom = max(b["x"] + b["width"] for b in boxes), max(b["y"] + b["height"] for b in boxes)
    width, height = page.evaluate("() => [innerWidth, innerHeight]")
    if bottom <= 0 or top >= height or right <= 0 or left >= width:
        return   # not where you could see it
    picture = Image.open(io.BytesIO(page.screenshot(timeout=15000))).convert("RGB")
    scale = picture.width / width
    frame = [round(v * scale) for v in (max(left - 3, 1), max(top - 3, 1), min(right + 3, width - 2), min(bottom + 3, height - 2))]
    ImageDraw.Draw(picture).rectangle(frame, outline=RED, width=max(2, round(2 * scale)))
    first = max(0, frame[1] - round(AROUND * scale))
    last = min(picture.height, frame[3] + round(AROUND * scale), first + round(TALLEST * scale))
    start = max(0, min(frame[0] - round(80 * scale), picture.width - round(NARROWEST * scale)))
    end = min(picture.width, max(frame[2] + round(80 * scale), start + round(NARROWEST * scale)))
    path.parent.mkdir(parents=True, exist_ok=True)
    picture.crop((start, first, end, last)).save(path, quality=80)


def take(frame, report, job_url: str) -> None:
    """After a page was filled: a picture of every question on it that needs you, with a red frame around its box."""
    needed = {question_key(q["label"]) for q in report.questions} | {question_key(label) for label, _why in report.attention}
    needed.discard("")
    if not needed or not job_url or not parking_enabled():
        return
    taken = 0
    try:
        page = getattr(frame, "page", frame)   # fill_form gets a page or a frame in it
        for f in scan(frame):   # listed again: the site may have redrawn the form since
            if question_key(f["label"]) not in needed or taken == MOST:
                continue
            try:
                boxes = [frame.locator(f'[data-aj="{i}"]').element_handle(timeout=1000) for i in (f.get("option_ids") or [f["id"]])]
                _picture(page, boxes, folder_for(job_url) / f"q_{_name(question_key(f['label'], f.get('nth')))}.jpg")
                taken += 1
            except Exception as e:
                run_log.log("FORM", "no picture of a question", field=f["label"], error=type(e).__name__)
    except Exception as e:
        run_log.log("FORM", "no pictures of the questions", error=type(e).__name__)
    run_log.log("FORM", "pictures of questions", taken=taken)


def take_page(page, job_url: str) -> None:
    """The page as it is now: where the job got stuck."""
    if not job_url:
        return
    try:
        path = folder_for(job_url) / PAGE
        path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path), type="jpeg", quality=70, timeout=10000)
    except Exception as e:
        run_log.log("FORM", "no picture of the page", error=type(e).__name__)


def after_try(page, job_url: str, result: str, began: float) -> None:
    """A try ended: keep only its own pictures when the job is parked, and none when it is done."""
    if result == "parked":
        take_page(page, job_url)
        forget(job_url, before=began)
    elif result == "error":   # it broke or was stopped: the questions saved before still count, so their pictures stay
        take_page(page, job_url)
    elif result in ("applied", "submitted-unverified", "skipped", "closed", "filled", "held"):
        forget(job_url)


def now() -> float:
    return time.time()
