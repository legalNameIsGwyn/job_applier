"""How far a resume and letter are tailored to a job.

    standard     the posting's wording, your real skills and projects
    bridge       also connects real experience to requirements you lack, one honest sentence each
    boilerplate  your resume as written plus a short general letter, for jobs far from your background

TAILOR_MODE in config/settings.py chooses; "auto" picks one per job from its compatibility percentage.
"""

import config.settings as _settings

MODES = ("standard", "bridge", "boilerplate")
TAILOR_MODE = getattr(_settings, "TAILOR_MODE", "auto")
BRIDGE_BELOW = getattr(_settings, "TAILOR_AUTO_BRIDGE_BELOW", 70)            # auto: compatibility % under this -> bridge
BOILERPLATE_BELOW = getattr(_settings, "TAILOR_AUTO_BOILERPLATE_BELOW", 30)  # auto: under this -> boilerplate


def choose_mode(job: dict, requested: str | None = None) -> tuple[str, str]:
    """(mode, why). requested is the --mode flag; otherwise TAILOR_MODE. "auto" decides from the compatibility %."""
    wanted = (requested or TAILOR_MODE or "auto").strip().lower()
    if wanted in MODES:
        return wanted, "chosen"
    if wanted != "auto":
        raise ValueError(f"TAILOR_MODE must be auto, standard, bridge or boilerplate (got {wanted!r}).")
    pct = job.get("compat_detail_pct")
    if pct is None:
        pct = job.get("compat_pct")
    if pct is None:
        return "standard", "auto: no compatibility percentage for this job"
    if pct >= BRIDGE_BELOW:
        return "standard", f"auto: compatibility {pct:g}%"
    if pct >= BOILERPLATE_BELOW:
        return "bridge", f"auto: compatibility {pct:g}%"
    return "boilerplate", f"auto: compatibility {pct:g}%"


MODE_COLORS = {"standard": "green", "bridge": "orange", "boilerplate": "yellow"}
