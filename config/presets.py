"""What the presets mean. Edit the tables to change what a preset does.

A preset is one word that stands for a group of detailed settings:

    PACING        "cautious" | "normal" | "fast"          config/apply_settings.py   how slowly the program works
    SUBMIT_MODE   "off" | "dry-run" | "safe-sites" | "all-sites"   config/apply_settings.py   whether and where --full-auto clicks Submit
    CHECK_IF_OPEN "off" | "basic" | "thorough"            config/settings.py         how hard it checks that a posting is still open

Each detailed setting in the config files is set to None, which means "follow the preset". A value you write
there instead (or put in a profile) wins over the preset for that one setting. A profile can also choose its own
preset, for example PACING = "cautious".

The numbers in "normal", "dry-run" and "basic" are what the program used before presets existed.

This file is read at the bottom of config/settings.py and config/apply_settings.py, after a profile's values are
applied. config/profile_loader.py skips this file when it looks for settings, so the names below are not settings.
"""

# ------------------------------------------------------------------------------------------ PACING
# LINKEDIN_CLICK_DELAY        seconds between LinkedIn postings (min, max)
# LINKEDIN_LONG_PAUSE_CHANCE  chance that a pause is a long one
# LINKEDIN_LONG_PAUSE_SECONDS how long a long pause is (min, max)
# LINKEDIN_COOLDOWN_MINUTES   wait after a login wall or bot check (min, max)
# LINKEDIN_CHECKS_BEFORE_PARK walls on one posting before it is parked
# JOB_PAUSE_SECONDS           pause after each application (--full-auto)
# FIELD_PAUSE_MS              pause after each form field, in milliseconds (--full-auto)
PACING_PRESETS = {
    "cautious": {
        "LINKEDIN_CLICK_DELAY": (15, 40),
        "LINKEDIN_LONG_PAUSE_CHANCE": 0.3,
        "LINKEDIN_LONG_PAUSE_SECONDS": (120, 300),
        "LINKEDIN_COOLDOWN_MINUTES": (45, 120),
        "LINKEDIN_CHECKS_BEFORE_PARK": 2,
        "JOB_PAUSE_SECONDS": (30, 120),
        "FIELD_PAUSE_MS": (250, 900),
    },
    "normal": {
        "LINKEDIN_CLICK_DELAY": (8, 20),
        "LINKEDIN_LONG_PAUSE_CHANCE": 0.2,
        "LINKEDIN_LONG_PAUSE_SECONDS": (60, 180),
        "LINKEDIN_COOLDOWN_MINUTES": (20, 60),
        "LINKEDIN_CHECKS_BEFORE_PARK": 3,
        "JOB_PAUSE_SECONDS": (15, 60),
        "FIELD_PAUSE_MS": (150, 700),
    },
    "fast": {
        "LINKEDIN_CLICK_DELAY": (5, 12),
        "LINKEDIN_LONG_PAUSE_CHANCE": 0.1,
        "LINKEDIN_LONG_PAUSE_SECONDS": (45, 90),
        "LINKEDIN_COOLDOWN_MINUTES": (10, 30),
        "LINKEDIN_CHECKS_BEFORE_PARK": 3,
        "JOB_PAUSE_SECONDS": (8, 30),
        "FIELD_PAUSE_MS": (100, 400),
    },
}

# ------------------------------------------------------------------------------------------ SUBMIT_MODE
# Only the site list is here. Whether anything is submitted at all ("off", "dry-run", or "on" for the last two modes)
# is read from SUBMIT_MODE itself by applying/submit/policy.py.
SAFE_SITES = ["greenhouse", "lever", "ashby"]
SUBMIT_MODE_PRESETS = {
    "off":        {"AUTO_SUBMIT_SITES": SAFE_SITES},
    "dry-run":    {"AUTO_SUBMIT_SITES": SAFE_SITES},
    "safe-sites": {"AUTO_SUBMIT_SITES": SAFE_SITES},
    "all-sites":  {"AUTO_SUBMIT_SITES": SAFE_SITES + ["workday", "generic"]},
}

# ------------------------------------------------------------------------------------------ CHECK_IF_OPEN
# CHECK_AVAILABILITY              drop postings that are already closed (LinkedIn: read from the page already downloaded)
# CHECK_AVAILABILITY_OTHER_SITES  also ask Indeed and other sites: one extra request per job
# AVAILABILITY_ASK                after the summary, ask you about saved jobs the sites would not answer for
# AVAILABILITY_RECHECK            find.py re-checks saved jobs that have documents
# INDEED_BROWSER_CHECK            check Indeed postings in a real browser for the "expired" banner
# CHECK_STILL_OPEN                apply.py checks the posting is still open before filling it
CHECK_IF_OPEN_PRESETS = {
    "off": {
        "CHECK_AVAILABILITY": False, "CHECK_AVAILABILITY_OTHER_SITES": False, "AVAILABILITY_ASK": False,
        "AVAILABILITY_RECHECK": False, "INDEED_BROWSER_CHECK": False, "CHECK_STILL_OPEN": False,
    },
    "basic": {
        "CHECK_AVAILABILITY": True, "CHECK_AVAILABILITY_OTHER_SITES": False, "AVAILABILITY_ASK": True,
        "AVAILABILITY_RECHECK": True, "INDEED_BROWSER_CHECK": True, "CHECK_STILL_OPEN": True,
    },
    "thorough": {
        "CHECK_AVAILABILITY": True, "CHECK_AVAILABILITY_OTHER_SITES": True, "AVAILABILITY_ASK": True,
        "AVAILABILITY_RECHECK": True, "INDEED_BROWSER_CHECK": True, "CHECK_STILL_OPEN": True,
    },
}

_GROUPS = {
    "PACING": PACING_PRESETS,
    "SUBMIT_MODE": SUBMIT_MODE_PRESETS,
    "CHECK_IF_OPEN": CHECK_IF_OPEN_PRESETS,
}


def _choice(g: dict, name: str):
    """The preset word for `name`: from this config file, or from config.settings (already loaded) for the other one."""
    if name in g:
        return g[name]
    import config.settings as shared
    return getattr(shared, name)


def _pick(name: str, value, table: dict) -> dict:
    word = str(value).strip().lower() if value is not None else ""
    if word not in table:
        raise SystemExit(f'[SETTINGS] {name} = {value!r} is not one of: {", ".join(table)}. '
                         f'Fix it in config\\ or in the active profile (python -m tools.profile show NAME).')
    return table[word]


def finish(g: dict) -> None:
    """Called at the bottom of config/settings.py and config/apply_settings.py, after apply_overrides(globals()).

    Fills every setting that is still None from its preset, and works out the settings that follow other settings."""
    for name, table in _GROUPS.items():
        keys = {key for row in table.values() for key in row}
        if not (keys & g.keys()):
            continue                                  # this preset's settings live in the other config file
        row = _pick(name, _choice(g, name), table)
        for key, value in row.items():
            if key in g and g[key] is None:
                g[key] = list(value) if isinstance(value, list) else value
    if "AUTO_ADVANCE" in g:                           # one value for every site, unless a site sets its own
        for site in ("WORKDAY", "GENERIC"):
            if g.get(f"{site}_AUTO_ADVANCE") is None:
                g[f"{site}_AUTO_ADVANCE"] = g["AUTO_ADVANCE"]
            if g.get(f"{site}_MAX_STEPS") is None:
                g[f"{site}_MAX_STEPS"] = g["MAX_FORM_PAGES"]
    if "SCRAPE_EVERY" in g:
        try:
            start, longest = g["SCRAPE_EVERY"]
            ok = 0 < float(start) <= float(longest)
        except (TypeError, ValueError):
            ok = False
        if not ok:
            raise SystemExit(f'[SETTINGS] SCRAPE_EVERY = {g["SCRAPE_EVERY"]!r} must be two numbers of minutes, '
                             f'the first wait and the longest wait, like (60, 360).')
        if g.get("LOOP_BACKOFF_START_MINUTES") is None:
            g["LOOP_BACKOFF_START_MINUTES"] = start
        if g.get("LOOP_BACKOFF_MAX_MINUTES") is None:
            g["LOOP_BACKOFF_MAX_MINUTES"] = longest
