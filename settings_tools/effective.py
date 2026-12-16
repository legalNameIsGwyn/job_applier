"""What a setting is right now for a profile, and where that value comes from."""

import ast
import json
import os
import subprocess
import sys

from config import profile_loader as PL
from console.colors import warn
from settings_tools.catalogue import default_value, Info, preset_of
from settings_tools.terminal import fail


def effective_values(profile: str | None) -> dict:
    """{NAME: value} as the programs will see them for this profile. Runs the real config loader in a child
    process, so presets, renamed settings and overrides all resolve exactly as they do in a normal run."""
    if not profile or profile == PL.DEFAULTS:
        return {n: default_value(n, stem) for n, stem in PL.known_names().items()}
    code = ("import json, importlib, sys\nfrom config import profile_loader as PL\nout = {}\n"
            "for name, stem in PL.known_names().items():\n"
            "    out[name] = repr(getattr(importlib.import_module('config.' + stem), name, None))\n"
            "print('@@' + json.dumps(out))\n")
    env = {k: v for k, v in os.environ.items() if k != "JOB_PROFILE"}
    done = subprocess.run([sys.executable, "-c", code, "--profile", profile], cwd=PL.PROJECT_DIR, env=env,
                          capture_output=True, text=True)
    marker = next((l for l in done.stdout.splitlines() if l.startswith("@@")), None)
    if done.returncode or marker is None:
        fail((done.stderr or done.stdout).strip().splitlines()[-1] if (done.stderr or done.stdout).strip() else
             f"could not load profile {profile}")
    return {k: ast_or_text(v) for k, v in json.loads(marker[2:]).items()}


def ast_or_text(text: str):
    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return text   # a path or other object: shown as text


def resolve_profile(name: str | None):
    """(name, Resolved or None). None = the default profile; a missing profile falls back to defaults with a note."""
    name = name or PL.default_name()
    if name == PL.DEFAULTS:
        return PL.DEFAULTS, None
    try:
        return name, PL.resolve(name)
    except PL.ProfileError as e:
        print(warn(f"{e}  Showing the shared defaults instead."))
        return PL.DEFAULTS, None


def source_of(name: str, res, info: Info) -> str:
    if name in PL.LOCKED:
        return "machine-wide"
    if res is not None and name in res.overrides:
        owner = res.origins[name]
        return f"profile {owner}" if owner == res.name else f"from {owner}"
    group = preset_of(name)
    if group and info.literal and info.raw is None:
        return f"preset {group}"
    return "default"


def values_for_edit(profile: str | None) -> dict:
    """Like effective_values, for showing "now" while you change a setting. A profile that has no resume.json yet (one just
    created) can't be loaded, so it shows the shared defaults instead of stopping."""
    if profile and profile != PL.DEFAULTS and not (PL.profile_dir(profile) / "resume.json").is_file():
        return effective_values(None)
    return effective_values(profile)
