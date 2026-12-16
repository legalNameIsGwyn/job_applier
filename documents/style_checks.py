"""Plain, specific writing without the usual AI tells.

The rules go into the prompt, then clean_style() fixes mechanical tells, slop_flags() catches the rest and
unsupported_numbers() finds invented figures. STYLE_RULES and SLOP_PATTERNS are edited in config/writing_style.py.
"""

import re

from config.writing_style import SLOP_PATTERNS

# Plain, specific writing without the usual AI tells. Rules go into the prompt,
# then clean_style() fixes mechanical tells and slop_flags() catches the rest.

# STYLE_RULES and SLOP_PATTERNS are edited in config/writing_style.py

def clean_style(text: str) -> str:
    """Fix mechanical AI tells: curly quotes and em/en dashes."""
    text = (text.replace("‘", "'").replace("’", "'")
                .replace("“", '"').replace("”", '"'))
    text = re.sub(r"\s*[—–]\s*", ", ", text)  # em dash / en dash -> comma
    return re.sub(r"\s+", " ", text).strip()


def slop_flags(text: str) -> list[str]:
    """Return 'category: matched text' for each AI-sounding pattern found."""
    flags = []
    for label, pattern in SLOP_PATTERNS.items():
        for m in re.finditer(pattern, text, re.I):
            flags.append(f"{label}: \"{m.group(0).strip()}\"")
    return flags


def unsupported_numbers(text: str, *sources: str) -> list[str]:
    """Numbers in `text` that appear in none of the sources (a sign of invented metrics)."""
    haystack = " ".join(sources)
    found = re.findall(r"\d+(?:[.,]\d+)?%?", text)
    return sorted({n for n in found if n not in haystack})
