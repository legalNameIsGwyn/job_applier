"""The buttons of a page that has no clear Submit button, with pictures that show where each one is (remote/send_one.py)."""

import io
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from applying.submit.find_button import BUTTONS, words_now
from runtime import run_log

MOST = 20            # what fits under one Discord message
MOST_PICTURES = 8
LIKELY = re.compile(r"\b(submit|send|apply|finish|complete|confirm|done)\b", re.IGNORECASE)
SELECTOR = BUTTONS + ", a[class*=btn i], a[class*=button i]"
RED = (214, 32, 32)


def find_buttons(page) -> list[dict]:
    """The visible buttons in the order of the page: [{"n", "text", "enabled", "element"}]. Too many: the likely ones are kept."""
    found = []
    for frame in page.frames:
        try:
            elements = frame.locator(SELECTOR).filter(visible=True).element_handles()[:100]
        except Exception:
            continue   # a frame that went away
        for element in elements:
            try:
                if element.evaluate("(e, s) => !!(e.parentElement && e.parentElement.closest(s))", SELECTOR):
                    continue   # drawn inside another button
                found.append(dict(text=words_now(element)[:80], enabled=element.is_enabled(), element=element))
            except Exception:
                continue
    if len(found) > MOST:
        keep = sorted(range(len(found)), key=lambda i: (not LIKELY.search(found[i]["text"]), not found[i]["text"], -i))[:MOST]   # a form's last buttons come last
        found = [found[i] for i in sorted(keep)]
    for n, button in enumerate(found, 1):
        button["n"] = n
    run_log.log("SUBMIT", "buttons to choose from", found=len(found))
    return found


def take_pictures(page, buttons: list[dict], folder: Path, name: str) -> list[str]:
    """What you see around each button, with its number on it. Buttons that are near each other share a picture."""
    files, shown = [], set()
    for button in buttons:
        if button["n"] in shown or len(files) == MOST_PICTURES:
            continue
        try:
            button["element"].evaluate("e => e.scrollIntoView({block: 'center', behavior: 'instant'})")
            page.wait_for_timeout(150)
            width, height = page.evaluate("() => [innerWidth, innerHeight]")
            boxes = {b["n"]: b["element"].bounding_box() for b in buttons}
            here = {n: b for n, b in boxes.items() if b and b["x"] >= 0 and b["y"] >= 0 and b["x"] < width and b["y"] + b["height"] <= height}
            if button["n"] not in here:
                continue
            picture = Image.open(io.BytesIO(page.screenshot(timeout=15000))).convert("RGB")
            _draw(picture, here, picture.width / width)
            files.append(f"{name}_{len(files) + 1}.jpg")
            picture.save(folder / files[-1], quality=80)
            shown.update(here)
        except Exception as e:
            run_log.log("REMOTE", "no picture of a button", error=type(e).__name__)
    return files


def _draw(picture, boxes: dict, scale: float) -> None:
    """A red frame and a number for each button. Drawn on the picture: the page itself is not touched."""
    draw, font = ImageDraw.Draw(picture), ImageFont.load_default(size=round(20 * scale))
    for n, box in boxes.items():
        left, top, right, bottom = (round(v * scale) for v in (box["x"] - 3, box["y"] - 3, box["x"] + box["width"] + 3, box["y"] + box["height"] + 3))
        draw.rectangle((left, top, right, bottom), outline=RED, width=max(2, round(3 * scale)))
        _, _, wide, tall = draw.textbbox((0, 0), str(n), font=font)
        pad = round(5 * scale)
        x, y = left, top - tall - 2 * pad if top - tall - 2 * pad >= 0 else bottom   # above the button, so its words stay readable
        draw.rectangle((x, y, x + wide + 2 * pad, y + tall + 2 * pad), fill=RED)
        draw.text((x + pad, y + pad), str(n), fill="white", font=font)
