"""Fitting an answer to a question's choices: "Yes" matches "Yes, I am authorized", VA matches Virginia."""

import re

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
    "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}
CHOICE_KINDS = {"select", "radio", "combobox", "buttons", "checkboxes"}   # buttons: Yes / No drawn as two buttons; checkboxes: one question, several boxes
DECLINE_RE = re.compile(
    r"decline|prefer not|do not wish|don.?t wish|not to (say|answer|disclose|identify|specify)|choose not|rather not|(do not|don.?t) want to (answer|say|disclose|identify)",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


def pick_option(answer: str, options: list[str]) -> str | None:
    """The option that best matches `answer` ("Yes" matches "Yes, I am authorized"), or None."""
    a = normalize(answer)
    if not a:
        return None
    normed = [(o, normalize(o)) for o in options]
    for o, n in normed:
        if n == a:
            return o
    for o, n in normed:
        if n.startswith(a + " ") or a.startswith(n + " "):
            return o
    if len(a) >= 4:
        for o, n in normed:
            if re.search(rf"\b{re.escape(a)}\b", n):
                return o
    return None


def pick_decline(options: list[str]) -> str | None:
    return next((o for o in options if DECLINE_RE.search(o)), None)


def label_key(label: str) -> str:
    return normalize(label)


def question_key(label: str, nth: int | None = None) -> str:
    """The key of a question of one job. nth: it is on the page more than once, and this is the nth."""
    return label_key(label) + (f" #{nth}" if nth else "")


def fit(text: str, kind: str, options: list[str]) -> str | None:
    """For choice fields the answer must be one of the options; text fields take it as is."""
    if kind in CHOICE_KINDS and options:
        return pick_option(text, options) or (
            pick_option(STATES[text.upper()], options) if text.upper() in STATES else None)
    return text
