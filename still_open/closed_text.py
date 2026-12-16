"""The words on a page that mean the posting is closed."""

import re

CLOSED_TEXT = re.compile(
    r"no longer (accepting|taking|receiving|available|open|hiring)|"
    r"(not|stopped) (currently )?(accepting|taking|receiving|reviewing) (new |any )?(applications?|applicants?)|"
    r"(position|job|role|posting|requisition|opening) (has been |is |was )?(filled|closed|expired|removed|unavailable)|"
    r"this (job|position|posting) (is|has been) (closed|filled|removed|no longer)|"
    r"applications? (are |is |have been )?closed|applicants? (are )?no longer|"
    r"job (not found|has expired)|"
    r"the page you.?re looking for (doesn.?t|does not) exist|couldn.?t find (that|this) (job|position)",
    re.IGNORECASE,
)


def closed_in_text(text: str) -> bool:
    """True if page text says the posting is closed (scripts, styles and comments are ignored)."""
    text = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1\s*>|<!--.*?-->", " ", text or "")
    return bool(CLOSED_TEXT.search(text))
