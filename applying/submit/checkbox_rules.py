"""Which required checkboxes --full-auto ticks (AUTO_TICK_BOXES). See policy.py for the whole submit policy."""

import re

import config.answers as _answers
import config.apply_settings as _cfg
from applying.submit.warn_once import warn_once
from runtime import run_log
from runtime.run_mode import full_auto

KINDS = ("consent", "attestation")

# On top of config.answers.NEVER_ANSWER (signature|certify|attest|under penalty): other wording of a legal statement.
# The only boxes called "consent": privacy, terms, data processing/protection, and permission to be contacted.
CONSENT_PATTERN = (r"privacy|terms (of|and)|terms\s*&|data (processing|protection|policy)|gdpr|cookie"
                   r"|(receive|contact(ed)?|reach(ed)?|call(ed)?).{0,40}(text|sms|e-?mail|phone|call|message)"
                   r"|(text|sms|e-?mail|phone|call|message).{0,40}(receive|contact)")
ATTESTATION_EXTRA = r"declare|true and (correct|complete|accurate)|accurate and complete|truthful|false (statement|information)|misrepresent|perjury|falsif"


def tick_boxes() -> set[str]:
    """AUTO_TICK_BOXES as a set of KINDS. "all" means both; unknown entries are ignored (and said once)."""
    raw = getattr(_cfg, "AUTO_TICK_BOXES", ["consent"])
    if raw is None:
        raw = []
    if isinstance(raw, str):
        raw = [raw]
    kinds: set[str] = set()
    for entry in raw:
        name = str(entry).strip().lower()
        if name == "all":
            kinds.update(KINDS)
        elif name in KINDS:
            kinds.add(name)
        else:
            warn_once(f"box:{name}", f'AUTO_TICK_BOXES: "{entry}" is not "consent", "attestation" or "all": ignored.')
    return kinds


def classify_checkbox(label: str) -> str:
    """"attestation" (a legal statement), "consent" (clearly privacy / terms / data processing / contact permission),
    or "other" (anything else; never ticked). Attestation wins when both match."""
    text = label or ""
    if re.search(getattr(_answers, "NEVER_ANSWER", r"signature|certify|attest|under penalty"), text, re.IGNORECASE) \
            or re.search(ATTESTATION_EXTRA, text, re.IGNORECASE):
        return "attestation"
    if re.search(CONSENT_PATTERN, text, re.IGNORECASE):
        return "consent"
    return "other"


def checkbox_decision(label: str) -> tuple[str, bool]:
    """(kind, tick) for a required checkbox. tick is True only in --full-auto and only for a kind in AUTO_TICK_BOXES."""
    kind = classify_checkbox(label)
    tick = full_auto() and kind != "other" and kind in tick_boxes()
    run_log.log("POLICY", "required checkbox", field=label, kind=kind, tick=tick, allowed=",".join(sorted(tick_boxes())) or "none")
    return kind, tick
