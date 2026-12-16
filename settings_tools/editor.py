"""python -m tools.settings set: checks a new value and writes it into the right file, leaving the rest alone."""

import ast
import json
import re
from pathlib import Path

from config import profile_loader as PL
from console.colors import good, paint, warn
from settings_tools.catalogue import canonical, default_value, preset_groups
from settings_tools.effective import values_for_edit
from settings_tools.terminal import fail, short


def parse_value(text: str, expected):
    low = text.strip().lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("none", "null"):
        return None
    try:
        value = ast.literal_eval(text)
    except (ValueError, SyntaxError):
        value = text
    if isinstance(expected, str) and not isinstance(value, str):
        return text   # a text setting: 2024 means the text "2024"
    return value


def check_value(name: str, value, current):
    """(value, error). Converts a list to a tuple where the setting is a tuple; checks the type."""
    group_table = preset_groups().get(name)
    if group_table is not None:
        if str(value).strip().lower() not in group_table:
            return value, f"{name} must be one of: {', '.join(group_table)}"
        return str(value).strip().lower(), None
    if current is None or value is None:
        return value, None
    if isinstance(current, bool):
        return (value, None) if isinstance(value, bool) else (value, f"{name} is on/off: use true or false")
    if isinstance(current, (int, float)):
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        return (value, None) if ok else (value, f"{name} is a number")
    if isinstance(current, str):
        return (value, None) if isinstance(value, str) else (value, f"{name} is text: put it in quotes")
    if isinstance(current, tuple):
        if isinstance(value, (list, tuple)):
            return tuple(value), None
        return value, f"{name} is a pair or list of values, like (8, 20)"
    if isinstance(current, list):
        return (list(value), None) if isinstance(value, (list, tuple)) else (value, f"{name} is a list, like [\"a\", \"b\"]")
    if isinstance(current, dict):
        return (value, None) if isinstance(value, dict) else (value, f"{name} is a dictionary, like {{\"a\": 1}}")
    return value, f"{name} is a file location or other computed value: edit it by hand in config\\"


def literal(value, indent: str = "", width: int = 96) -> str:
    """The Python text for a value, as written into a config or profile file. Long lists get one item per line, long
    texts keep their lines (triple quotes), and a path inside the project is written from PROJECT_DIR."""
    if isinstance(value, Path):
        try:
            inside = value.resolve().relative_to(PL.PROJECT_DIR)
            return "PROJECT_DIR / " + " / ".join(literal(part) for part in inside.parts)
        except ValueError:
            return literal(str(value))
    if isinstance(value, str):
        if "\n" in value and '"""' not in value and "\\" not in value and not value.endswith('"'):
            return '"""' + value + '"""'
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple, dict)):
        if isinstance(value, dict):
            items = [f"{literal(k)}: {literal(v)}" for k, v in value.items()]
            open_, close = "{", "}"
        else:
            items = [literal(v) for v in value]
            open_, close = ("[", "]") if isinstance(value, list) else ("(", ")")
        flat = open_ + ", ".join(items) + ("," if isinstance(value, tuple) and len(items) == 1 else "") + close
        if len(flat) + len(indent) <= width:
            return flat
        return open_ + "\n" + "".join(f"{indent}    {item},\n" for item in items) + indent + close
    return repr(value)


def _offset(lines: list, line: int, byte_col: int) -> int:
    return sum(len(l) for l in lines[: line - 1]) + len(lines[line - 1].encode("utf-8")[:byte_col].decode("utf-8"))


def replace_value(text: str, node_value, new_text: str) -> str:
    lines = text.splitlines(keepends=True)
    a = _offset(lines, node_value.lineno, node_value.col_offset)
    b = _offset(lines, node_value.end_lineno, node_value.end_col_offset)
    return text[:a] + new_text + text[b:]


def edit_assignment(text: str, name: str, new_value, expect_literal_note: list):
    """Replace the value of NAME = ... in text. Returns the new text, or None if it isn't assigned there."""
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id == name:
            try:
                ast.literal_eval(node.value)
            except ValueError:
                expect_literal_note.append(ast.unparse(node.value))
            return replace_value(text, node.value, literal(new_value))
    return None


def cmd_set(args) -> None:
    name = canonical(args.name)
    stem = PL.known_names()[name]
    current = default_value(name, stem)
    value = parse_value(args.value, current)
    value, error = check_value(name, value, current)
    if error:
        fail(error)
    if bool(args.profile) == bool(args.is_global):
        fail("Say where to change it: --profile NAME (one profile) or --global (the shared default).")
    note = []
    if args.is_global:
        path = PL.CONFIG_DIR / f"{stem}.py"
        old_text = path.read_text(encoding="utf-8")
        new_text = edit_assignment(old_text, name, value, note)
        label = f"config\\{stem}.py"
        if new_text is None:
            fail(f"Couldn't find {name} in {label}.")
    else:
        if name in PL.LOCKED:
            fail(f"{name} is machine-wide: a profile can't change it. Use --global instead.")
        if not PL.profile_file(args.profile).is_file():
            fail(f"No profile named '{args.profile}'. Existing profiles: {', '.join(PL.list_profiles()) or 'none yet'}.")
        path = PL.profile_file(args.profile)
        old_text = path.read_text(encoding="utf-8")
        label = f"profiles\\{args.profile}\\profile.py"
        new_text = edit_assignment(old_text, name, value, note)
        if new_text is None:
            template = re.compile(rf"^#\s*{name}\s*=.*$", re.M)
            if template.search(old_text):
                new_text = template.sub(lambda m: f"{name} = {literal(value)}", old_text, count=1)
            else:
                new_text = old_text + ("" if old_text.endswith("\n") or not old_text else "\n") + f"{name} = {literal(value)}\n"
    try:
        ast.parse(new_text)
    except SyntaxError as e:
        fail(f"That would leave {label} with a syntax error ({e.msg}); nothing was changed.")
    old = current if args.is_global else values_for_edit(args.profile).get(name)
    shown_old = short(old, 60)
    print(f"  {paint(name, 'white', True)}   {label}")
    print(f"  {shown_old}  →  {paint(short(value, 60), 'green', True)}")
    for expr in note:
        print(warn(f"this replaces the expression {expr}, so any environment variable it read no longer applies."))
    if args.dry_run:
        print(paint("  --dry-run: nothing was written.", "gray"))
        return
    path.write_text(new_text, encoding="utf-8")
    print(good(f"saved to {label}. Restart a running program to use it."))
    if not args.is_global and args.profile:
        print(paint(f"  Check the profile: python -m tools.profile check {args.profile}", "gray"))
