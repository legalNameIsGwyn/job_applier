"""See every kind of output and every color without running the pipeline.

    python -m console.demo              prints every kind of line once
    python -m console.demo --colors     lists the color names (add "all" for the numbers 0-255 too)
"""

import logging
import sys

from console.colors import COLOR_CODES, COLORS, DEFAULT_COLORS, paint, role, TAG_COLORS
from console.job_card import job_block
from console.layout import INDENT, section, wrap
from console.library_logs import route_library_logs
from console.lines import banner, decision, job_head, note, say, step, tag

SAMPLE_JOB = {
    "title": "Intermediate Developer (Web Content Administrator)",
    "company": "Example Tech Solutions, Inc",
    "location": "Springfield, VA, USA",
    "job_url": "https://careers.example.com/jobs/12345",
    "apply_url": None,
    "match_score": 6.0, "compat_pct": 76.9, "compat_detail_pct": 41.7, "compat_capped": False,
    "compat_missing": [
        {"text": "U.S. citizen", "hard": True, "required": True},
        {"text": "Three years of experience with HTML, jQuery, Web Services, and SharePoint Designer", "hard": False},
        {"text": "Experience working with end users for requirements gathering", "hard": False},
    ],
    "matched_skills": ["HTML5", "JavaScript", "SharePoint", "Manual Testing", "Quality Assurance"],
    "gaps": ["Two years of experience developing and implementing workflow systems"],
    "salary": "$55k-$70k/yr",
    "description": (
        "Example Tech Solutions specializes in the delivery of professional business and information management "
        "services. We offer government and commercial clients a comprehensive portfolio of services that identify, "
        "design and deliver technology solutions for their teams.\n\n"
        "Requirements\n"
        "- Associate's degree in a technical or related field, or an Information Technology (IT) software "
        "development certification\n"
        "- Three (3) years of experience with HyperText Markup Language (HTML), jQuery, Web Services, and "
        "SharePoint Designer\n"
        "- Two (2) years of experience developing and implementing workflow systems\n\n"
        "This is a contract position. U.S. citizenship is required.\n"
    ),
}


def demo() -> None:
    """python -m console.demo   Prints every kind of output once, so you can check colors without running the pipeline."""
    from datetime import datetime

    banner("software", "SEMI-AUTO", "qwen2.5:7b", "Jane Doe", 5, datetime.now().strftime("%a %Y-%m-%d %H:%M"))
    step(1, "SCRAPE", "Searching linkedin, indeed for 2 search term(s) in Norfolk, VA.")
    print()
    for name in TAG_COLORS:
        tag(name, f"{name.title()} lines look like this")
    logging.getLogger("jobspy.linkedin").error("response status code 429 (blocked: use a proxy)")
    logging.getLogger("jobspy.linkedin").warning("empty page at start=20 (the end of the results, or throttled)")

    step(3, "SCORE", "One line per job.")
    print()
    job_head("Junior Software Engineer", "Example Tech Solutions, Inc", "https://careers.example.com/jobs/1")
    decision("ok", "scored: 7.4/10 suitability")
    decision("bad", "filtered: blocked title ('Senior')")
    decision("skip", "duplicate: same posting as one already saved")
    decision("warn", "documents: no employer link found")
    say("found", "84 unique jobs across 2 sites, 12 new")
    note("Gray text explains a section.")

    step(5, "RESULTS", right="sample job")
    print()
    print(section("BEST NEW MATCHES (5+)", paint("1 shown", "gray")))
    print()
    job_block(SAMPLE_JOB, "bridge")

    print()
    print(section("COLORS IN USE", paint("change them in CONSOLE_COLORS, config/settings.py", "gray")))
    for name in DEFAULT_COLORS:
        shown = role(name, "gray")
        text = f"{name.ljust(12)} {COLORS.get(name, DEFAULT_COLORS[name])}"
        auto = "  (green / yellow / gray by the number)" if str(COLORS.get(name)) == "auto" else ""
        print(INDENT + paint("████", shown) + "  " + text + paint(auto, "gray"))
    print()


def colors(everything: bool = False) -> None:
    """python -m console.demo --colors   Lists the color names (add 'all' for the numbers 0-255 too)."""
    print()
    print(section("COLOR NAMES", paint("use them in CONSOLE_COLORS and CONSOLE_TAG_COLORS (config/settings.py)", "gray")))
    for name in COLOR_CODES:
        print(INDENT + paint("████", name) + "  " + name)
    print()
    print(wrap('Or a number 0-255 (add "all" to list them), or "#rrggbb" for any color.', color="gray"))
    if everything:
        print()
        for start in range(0, 256, 12):
            print(INDENT + "".join(paint("██", n) + f" {n:<4}" for n in range(start, min(start + 12, 256))))
    print()


route_library_logs()


if __name__ == "__main__":
    if "--colors" in sys.argv:
        colors("all" in sys.argv)
    else:
        demo()
