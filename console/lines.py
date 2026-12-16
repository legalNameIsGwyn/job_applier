"""The lines a run prints: stage headers, job headings, [TAG] lines, decisions and notes. Each is also written to the run log."""

import textwrap

from console.colors import paint, role, TAG_COLORS
from console.layout import INDENT, LABEL, WIDTH, wrap
from runtime.run_log import log as _log

_DECISIONS = {"ok": ("✔", "green"), "bad": ("✗", "red"), "skip": ("≡", "gray"), "warn": ("⚠", "yellow")}


def banner(profile: str, mode: str, model: str, name: str, min_score, when: str, score_label: str = "docs") -> None:
    """The slim header at the top of a run: a title, then two short rows of settings."""
    rows = [
        [("profile", profile), ("mode", mode), ("model", model)],
        [("resume", name), (score_label, f"{min_score:g}+"), ("started", when)],
    ]
    dot = paint("  ·  ", "gray")
    print()
    print(INDENT + paint("JOB SCRAPER", role("heading"), True))
    for row in rows:
        print(INDENT + dot.join(paint(k, role("label")) + " " + paint(str(v), role("value")) for k, v in row))


def step(n, title: str, desc: str = "", right: str = "") -> None:
    """ ━━ 2  PRE-FILTER ━━━━━━━━   (n=None leaves the number out; right is shown at the end of the rule)"""
    _log("STEP", title, number=n, detail=desc or None, right=right or None)
    head = f" ━━ {n}  {title} " if n is not None else f" ━━ {title} "
    tail = f" {right}" if right else ""
    fill = max(3, WIDTH - len(head) - len(tail))
    print()
    print(paint(" ━━ ", role("rule"), True) + paint(head[4:], role("heading"), True)
          + paint("━" * fill, role("rule"), True) + paint(tail, "gray"))
    if desc:
        print()
        print(wrap(desc, color="gray"))


def job_head(title: str, company: str, url: str = "") -> None:
    """   Title · Company   (wrapped)  then the URL on its own line."""
    _log("JOB", title, company=company or None, url=url or None)
    text = f"{title} · {company}" if company else title
    lines = textwrap.wrap(text, WIDTH - len(INDENT)) or [""]
    split = len(title)
    out, used = [], 0
    for ln in lines:   # title in bold white, the company part in white
        start = used
        used += len(ln) + 1
        if start >= split:
            out.append(paint(ln, "white"))
        elif start + len(ln) <= split:
            out.append(paint(ln, "white", True))
        else:
            cut = split - start
            out.append(paint(ln[:cut], "white", True) + paint(ln[cut:], "white"))
    print("\n".join(INDENT + ln for ln in out))
    if url:
        print(INDENT + paint(url, "gray"))


def decision(kind: str, text: str) -> None:
    """   ✔ scored: ...   The word before the first ':' is bold in the decision's color."""
    _log("RESULT", kind, text=text)
    mark, color = _DECISIONS.get(kind, ("•", "white"))
    word, sep, rest = text.partition(":")
    lead = INDENT + paint(mark, color, True) + " "
    if sep:
        body = textwrap.wrap(f"{word}:{rest}", WIDTH - len(INDENT) - 2) or [""]
        first = body[0]
        first = paint(first[:len(word) + 1], color, True) + first[len(word) + 1:]
        print("\n".join([lead + first] + [INDENT + "  " + ln for ln in body[1:]]))
    else:
        print(wrap(text, lead, INDENT + "  ", color=color))


def say(label: str, text: str, color: str | None = None) -> None:
    """   found    84 unique jobs ...   (label gray, padded to LABEL)"""
    _log("SAY", label, text=text)
    first = INDENT + paint(label.ljust(LABEL), role("label")) + " "
    print(wrap(text, first, INDENT + " " * (LABEL + 1), color=color))


def note(text: str) -> None:
    _log("NOTE", text)
    print(wrap(text, color="gray"))


def tag(name: str, text: str = "", kind: str | None = None) -> None:
    """   [SCRAPER] text   with the tag in its own color.

    kind "bad" or "warn" adds a red ✗ or a yellow ⚠ after the tag and colors the text to match.
    """
    _log(name, text, kind=kind)
    color = TAG_COLORS.get(name.upper(), "white")
    label = paint("[", "gray") + paint(name.upper(), color, True) + paint("]", "gray")
    first, rest = INDENT + label + " ", INDENT + " " * (len(name) + 3)
    if not text:
        print(INDENT + label)
    elif kind in _DECISIONS:
        mark, mark_color = _DECISIONS[kind]
        print(wrap(text, first + paint(mark, mark_color, True) + " ", rest + "  ", color=mark_color))
    else:
        print(wrap(text, first, rest))
