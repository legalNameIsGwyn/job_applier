"""Every setting there is: its description, section and default, read from the config files themselves."""

import ast
import difflib
import importlib
import io
import re
import tokenize
from dataclasses import dataclass, field

from config import profile_loader as PL
from console.colors import warn
from settings_tools.terminal import fail

MAIN_FILES = ["settings", "apply_settings", "filter_rules"]   # the files with an EVERYDAY section


@dataclass
class Info:
    name: str
    stem: str                    # "settings", "apply_settings", ...
    line: int                    # first line of the assignment
    end_line: int
    value_start: tuple           # (line, byte column) of the value
    value_end: tuple
    doc: list = field(default_factory=list)   # comment lines right above it
    inline: str = ""             # comment at the end of its last line
    section: str = ""            # the "# ---- topic" heading above it
    everyday: bool = False
    literal: bool = True         # the value is a plain Python literal (not os.environ.get(...), a path...)
    raw: object = None           # that literal (None when it is not one, or when the file says None)


_BANNER = re.compile(r"^#\s*(?:-{3,}|={3,})\s*(.*?)\s*(?:-+|=+)?\s*$")


def read_config(stem: str) -> dict:
    """{NAME: Info} for every setting in config/<stem>.py, found by reading the file (nothing is imported)."""
    path = PL.CONFIG_DIR / f"{stem}.py"
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    comments = {}
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type == tokenize.COMMENT:
            comments[tok.start[0]] = tok.string.lstrip("#").strip()
    everyday_from = next((i for i, l in enumerate(lines, 1) if l.startswith("# EVERYDAY SETTINGS")), None)
    advanced_from = next((i for i, l in enumerate(lines, 1) if l.startswith("# ADVANCED")), None)
    found = {}
    for node in ast.parse(text).body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id.isupper()):
            continue
        doc, i = [], node.lineno - 2
        while i >= 0 and lines[i].lstrip().startswith("#") and not _BANNER.match(lines[i].strip()):
            doc.append(lines[i].lstrip("# ").rstrip())
            i -= 1
        section = ""
        for j in range(node.lineno - 2, -1, -1):
            m = _BANNER.match(lines[j].strip())
            if m and m.group(1) and not m.group(1).startswith(("EVERYDAY", "ADVANCED")):
                section = m.group(1)
                break
        try:
            raw, literal = ast.literal_eval(node.value), True
        except ValueError:
            raw, literal = None, False
        found[node.targets[0].id] = Info(
            name=node.targets[0].id, stem=stem, line=node.lineno, end_line=node.end_lineno,
            value_start=(node.value.lineno, node.value.col_offset), value_end=(node.value.end_lineno, node.value.end_col_offset),
            doc=list(reversed(doc)), inline=comments.get(node.end_lineno, ""), section=section,
            everyday=bool(everyday_from and node.lineno > everyday_from and (advanced_from is None or node.lineno < advanced_from)),
            literal=literal, raw=raw)
    return found


def all_settings() -> dict:
    """{NAME: Info} across every config file that holds settings."""
    found = {}
    for stem in sorted(set(PL.known_names().values())):
        for name, info in read_config(stem).items():
            found.setdefault(name, info)
    return found


def default_value(name: str, stem: str):
    return getattr(importlib.import_module(f"config.{stem}"), name, None)


def preset_groups() -> dict:
    from config import presets
    return presets._GROUPS


def preset_of(name: str):
    """The preset (PACING, SUBMIT_MODE, CHECK_IF_OPEN) that fills this setting in, or None."""
    for group, table in preset_groups().items():
        if any(name in row for row in table.values()):
            return group
    return None


def canonical(name: str) -> str:
    """Upper-case the name, follow a rename, and say so; exit with suggestions if it isn't a setting."""
    name = name.strip().upper()
    if name in PL.RENAMED:
        target = PL.RENAMED[name]
        target = target if isinstance(target, str) else target[0]
        print(warn(f"{name} is now called {target}."))
        name = target
    if name not in PL.known_names():
        close = difflib.get_close_matches(name, list(PL.known_names()), n=3)
        fail(f"{name} isn't a setting." + (f" Did you mean {', '.join(close)}?" if close else "")
             + "  List them all: python -m tools.settings show --all")
    return name
